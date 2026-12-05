"""Explicit application configuration; no file or service access at import time.

Settings are private application configuration, not evidence or turn records.
Never serialize them into prompts or logs, including via dataclasses.asdict.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from urllib.parse import urlsplit


class ConfigurationError(ValueError):
    """A configuration problem described without including secret values."""


@dataclass(frozen=True, kw_only=True)
class Neo4jSettings:
    uri: str = field(repr=False)
    username: str = field(repr=False)
    password: str = field(repr=False)
    database: str | None = None


@dataclass(frozen=True, kw_only=True)
class GroqSettings:
    api_key: str | None = field(default=None, repr=False)

    @property
    def configured(self) -> bool:
        """Whether a key is supplied, not whether the account/API is reachable."""
        return self.api_key is not None and bool(self.api_key.strip())


@dataclass(frozen=True, kw_only=True)
class PathSettings:
    project_root: Path
    data_dir: Path
    model_bundle: Path
    cache_dir: Path
    log_dir: Path


@dataclass(frozen=True, kw_only=True)
class AppSettings:
    neo4j: Neo4jSettings | None
    groq: GroqSettings
    paths: PathSettings


_NEO4J_KEYS = {
    "URI": "NEO4J_URI",
    "USERNAME": "NEO4J_USERNAME",
    "PASSWORD": "NEO4J_PASSWORD",
    "DATABASE": "NEO4J_DATABASE",
}
_ENV_KEYS = frozenset({
    *_NEO4J_KEYS.values(), "NEO4J_CONFIG_FILE", "GROQ_API_KEY",
    "F1_DATA_DIR", "F1_MODEL_BUNDLE", "F1_CACHE_DIR", "F1_LOG_DIR",
})


def _read_text(path: Path, source: str) -> str:
    """Do not propagate filenames, file contents, or raw OS/decoder errors."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError, ValueError):
        raise ConfigurationError(f"Cannot read {source} configuration file") from None


def read_neo4j_config(path: str | Path) -> dict[str, str]:
    """Read the M2 KEY=VALUE syntax without importing its graph creation script.

    Return only supported keys. Like the M2 parser, keys are case-insensitive,
    whitespace is stripped, whole-line comments are skipped, and values are
    split at the first equals sign. Quotes and inline # characters are literal.
    Required connection fields are checked after configuration sources merge.
    """
    values: dict[str, str] = {}
    seen: set[str] = set()
    for line_number, raw_line in enumerate(_read_text(Path(path), "Neo4j").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigurationError(f"Neo4j configuration line {line_number}: expected KEY=VALUE")
        key, value = (part.strip() for part in line.split("=", 1))
        key = key.upper()
        if not key:
            raise ConfigurationError(f"Neo4j configuration line {line_number}: empty key")
        if key in seen:
            raise ConfigurationError(f"Neo4j configuration line {line_number}: duplicate key")
        seen.add(key)
        if key in {"URI", "USERNAME", "PASSWORD", "DATABASE"}:
            values[key] = value
    return values


def read_env_file(path: str | Path) -> dict[str, str]:
    """Parse single-line .env assignments without executing/interpolating values.

    Allow optional export, outer single/double quotes, and whitespace-prefixed
    inline comments. Backslashes and dollar signs remain literal. Multiline
    values and escaped quotes are intentionally not part of this file format.
    """
    values: dict[str, str] = {}
    seen: set[str] = set()
    for line_number, raw_line in enumerate(_read_text(Path(path), ".env").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, raw_value = line.partition("=")
        key = key.strip()
        if not separator or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) is None:
            raise ConfigurationError(f".env configuration line {line_number}: expected KEY=VALUE")
        if key in seen:
            raise ConfigurationError(f".env configuration line {line_number}: duplicate key")
        seen.add(key)
        raw_value = raw_value.strip()
        if raw_value.startswith(("'", '"')):
            closing = raw_value.find(raw_value[0], 1)
            if closing == -1:
                raise ConfigurationError(f".env configuration line {line_number}: unclosed quote")
            tail = raw_value[closing + 1:].strip()
            if tail and not tail.startswith("#"):
                raise ConfigurationError(f".env configuration line {line_number}: invalid quoted value")
            value = raw_value[1:closing]
        else:
            value = re.split(r"\s+#", raw_value, maxsplit=1)[0].rstrip()
        if key in _ENV_KEYS:
            values[key] = value
    return values


def _exists(path: Path, source: str) -> bool:
    try:
        return path.exists()
    except (OSError, ValueError):
        raise ConfigurationError(f"Cannot inspect {source} configuration file") from None


def _resolve_path(value: str | Path, root: Path, setting: str) -> Path:
    if not str(value).strip() or "\0" in str(value):
        raise ConfigurationError(f"{setting} must be a nonempty filesystem path")
    try:
        path = Path(value)
        return (path if path.is_absolute() else root / path).resolve()
    except (OSError, ValueError, RuntimeError):
        raise ConfigurationError(f"Cannot resolve {setting} path") from None


def _neo4j_settings(values: Mapping[str, str]) -> Neo4jSettings | None:
    required = ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD")
    if not any(values.get(key, "").strip() for key in _NEO4J_KEYS.values()):
        return None
    missing = [key for key in required if not values.get(key, "").strip()]
    if missing:
        raise ConfigurationError("Incomplete Neo4j configuration; missing " + ", ".join(missing))
    uri = values["NEO4J_URI"].strip()
    try:
        parsed = urlsplit(uri)
        valid = (bool(parsed.scheme and parsed.hostname)
                 and parsed.username is None and parsed.password is None
                 and not any(char.isspace() for char in uri))
        # Accessing port also validates its format/range without echoing the URI.
        if parsed.port is not None and parsed.port == 0:
            valid = False
    except ValueError:
        valid = False
    if not valid:
        raise ConfigurationError("NEO4J_URI must contain a scheme and host without embedded credentials")
    return Neo4jSettings(
        uri=uri, username=values["NEO4J_USERNAME"].strip(),
        password=values["NEO4J_PASSWORD"],
        database=values.get("NEO4J_DATABASE", "").strip() or None,
    )


def load_settings(
    *, project_root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> AppSettings:
    """Load process environment > root .env > M2 config, without connecting.

    An explicit environ mapping replaces os.environ for deterministic callers
    and tests. Relative paths are resolved against project_root, never against
    the caller's current directory. Missing automatic files are optional;
    NEO4J_CONFIG_FILE explicitly selects a required legacy file.

    Missing service credentials leave services unconfigured; partial Neo4j
    credentials or malformed existing files raise ConfigurationError. This
    function neither creates paths nor validates model/data file contents.
    """
    default_root = Path(__file__).resolve().parents[2]
    root = _resolve_path(project_root if project_root is not None else default_root,
                         Path.cwd(), "project_root")
    env_path = root / ".env"
    values = read_env_file(env_path) if _exists(env_path, ".env") else {}
    process = os.environ if environ is None else environ
    values.update({key: value for key, value in process.items() if key in _ENV_KEYS})

    legacy_override = values.get("NEO4J_CONFIG_FILE")
    legacy_path = _resolve_path(
        legacy_override if legacy_override is not None else "Milestone 2/config.txt",
        root, "NEO4J_CONFIG_FILE",
    )
    legacy = (read_neo4j_config(legacy_path)
              if legacy_override is not None or _exists(legacy_path, "Neo4j") else {})
    merged = {_NEO4J_KEYS[key]: value for key, value in legacy.items()}
    merged.update(values)

    defaults = {
        "F1_DATA_DIR": "Milestone 1/data",
        "F1_MODEL_BUNDLE": "Milestone 1/models/final_inference_models.joblib",
        "F1_CACHE_DIR": ".cache",
        "F1_LOG_DIR": "logs",
    }
    paths = {key: _resolve_path(merged.get(key, default), root, key)
             for key, default in defaults.items()}
    return AppSettings(
        neo4j=_neo4j_settings(merged),
        groq=GroqSettings(api_key=merged.get("GROQ_API_KEY", "").strip() or None),
        paths=PathSettings(
            project_root=root, data_dir=paths["F1_DATA_DIR"],
            model_bundle=paths["F1_MODEL_BUNDLE"], cache_dir=paths["F1_CACHE_DIR"],
            log_dir=paths["F1_LOG_DIR"],
        ),
    )
