"""Per-session JSONL persistence, atomically replaced and idempotent by turn ID."""
import json
import os
from pathlib import Path
from threading import RLock
from uuid import UUID, uuid4

from f1_assistant.serialization import to_json, to_json_value

_LOCK = RLock()


class PersistenceError(RuntimeError):
    pass


class TurnStore:
    def __init__(self, directory, session_id):
        self.path = Path(directory) / f"{UUID(session_id)}.jsonl"

    def read(self):
        if not self.path.exists():
            return []
        records = [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]
        ids = [r["turn_id"] for r in records]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate persisted turn IDs")
        return records

    def append(self, turn):
        """A failed write never triggers another query/provider call when retried."""
        temporary = self.path.with_suffix(f".{uuid4().hex}.tmp")
        try:
            with _LOCK:
                records = self.read()
                value = to_json_value(turn)
                for record in records:
                    if record["turn_id"] == turn.turn_id:
                        if record != value:
                            raise ValueError("Conflicting turn ID")
                        return
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with temporary.open("w", encoding="utf-8", newline="\n") as stream:
                    stream.write("".join(to_json(r) + "\n" for r in [*records, value]))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, self.path)
        except (OSError, ValueError, TypeError):
            raise PersistenceError("Turn could not be saved. Retry saving before closing this session.") from None
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass  # Keep the original sanitized persistence failure.
