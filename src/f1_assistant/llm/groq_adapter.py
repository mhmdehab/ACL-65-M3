"""One provider call per attempt, with sanitized, bounded retry accounting."""
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
import json
import math
import time

from groq import APIConnectionError, APIError, APIResponseValidationError, APIStatusError, APITimeoutError, Groq

from f1_assistant.contracts import LLMModelId, LLMResult, TokenUsage


TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 3
MAX_WAIT_SECONDS = 8


@dataclass(frozen=True)
class Attempt:
    category: str
    latency_ms: float
    wait_ms: float = 0
    usage: TokenUsage | None = None


@dataclass(frozen=True)
class GenerationCall:
    result: LLMResult
    attempts: tuple[Attempt, ...]
    retry_after_seconds: float | None = None


def _failure(error):
    if isinstance(error, (APITimeoutError, TimeoutError)):
        return "timeout", True
    if isinstance(error, (APIConnectionError, OSError)):
        return "connection", True
    if isinstance(error, APIStatusError):
        status = error.status_code
        if status == 429:
            return "rate_limit", True
        if status in (408, 409) or 500 <= status <= 599:
            return "transient_http", True
        if status in (401, 403):
            return "authentication", False
    return "provider_error", False


def _retry_after(error):
    response = getattr(error, "response", None)
    header = response.headers.get("retry-after") if response is not None else None
    if not header:
        return None
    try:
        delay = float(header)
    except ValueError:
        try:
            deadline = parsedate_to_datetime(header)
            if deadline.tzinfo is None:
                return None
            delay = max(0.0, deadline.timestamp() - time.time())
        except (ValueError, OverflowError, OSError):
            return None
    return delay if math.isfinite(delay) and delay >= 0 else None


def _usage(response):
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    details = getattr(usage, "completion_tokens_details", None)
    return TokenUsage(input_tokens=getattr(usage, "prompt_tokens", None),
                      output_tokens=getattr(usage, "completion_tokens", None),
                      total_tokens=getattr(usage, "total_tokens", None),
                      reasoning_tokens=getattr(details, "reasoning_tokens", None))


class GroqAdapter:
    def __init__(self, client=None, *, clock=time.monotonic, sleep=time.sleep):
        self.client = client
        self.clock = clock
        self.sleep = sleep

    @classmethod
    def from_settings(cls, settings):
        client = Groq(api_key=settings.api_key, max_retries=0, timeout=TIMEOUT_SECONDS) if settings.configured else None
        return cls(client)

    def generate(self, model_id, prompt, snapshot, fallback):
        model = LLMModelId(model_id)
        common = dict(provider="groq", model_id=model, prompt=prompt, evidence=(snapshot.reference,))
        attempts = []
        started = self.clock()
        usage = None
        cooldown = None
        if self.client is None:
            category = "missing_key"
        else:
            messages = json.loads(prompt.text)
            for index in range(MAX_ATTEMPTS):
                start = self.clock()
                usage = None
                try:
                    reply = self.client.chat.completions.create(
                        model=model.value, messages=messages, **prompt.generation_settings)
                except (json.JSONDecodeError, UnicodeDecodeError, APIResponseValidationError):
                    category = "malformed_response"
                    attempts.append(Attempt(category, (self.clock() - start) * 1000))
                    break
                except (APIError, OSError) as error:
                    category, transient = _failure(error)
                    elapsed = (self.clock() - start) * 1000
                    retry_after = _retry_after(error)
                    delay = retry_after if retry_after is not None else float(2 ** index)
                    retry = transient and index + 1 < MAX_ATTEMPTS and delay <= MAX_WAIT_SECONDS
                    before_wait = self.clock()
                    if retry:
                        self.sleep(delay)
                    attempts.append(Attempt(category, elapsed, (self.clock()-before_wait)*1000 if retry else 0))
                    if retry:
                        continue
                    if transient and (retry_after is not None or category == "rate_limit"):
                        cooldown = delay
                    break
                elapsed = (self.clock() - start) * 1000
                try:
                    usage = _usage(reply)
                    choices = reply.choices
                    if not isinstance(choices, list) or not choices:
                        raise ValueError("Expected a nonempty choices list")
                    choice = choices[0]
                    answer = choice.message.content
                    if choice.finish_reason == "length":
                        category = "output_limit"
                        attempts.append(Attempt(category, elapsed, usage=usage))
                        break
                    if (not isinstance(answer, str) or not answer.strip()
                            or choice.finish_reason != "stop" or getattr(choice.message, "tool_calls", None)):
                        raise ValueError("Incomplete final answer")
                except (IndexError, AttributeError, TypeError, ValueError):
                    category = "malformed_response"
                    attempts.append(Attempt(category, elapsed, usage=usage))
                    break
                attempts.append(Attempt("success", elapsed, usage=usage))
                result = LLMResult(**common, answer=answer.strip(), status="generated", usage=usage,
                                   latency_ms=(self.clock()-started)*1000)
                return GenerationCall(result, tuple(attempts))
        if not attempts:
            attempts.append(Attempt(category, 0))
        result = LLMResult(**common, status="fallback", error_message="API connection error",
                           latency_ms=(self.clock()-started)*1000 if self.client is not None else None,
                           answer=fallback, usage=usage)
        return GenerationCall(result, tuple(attempts), retry_after_seconds=cooldown)
