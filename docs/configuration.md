# Application configuration

[config.py](../src/f1_assistant/config.py) loads settings explicitly using the Python standard library. It does not connect to Neo4j or Groq, load models, create directories, or modify environment variables. Importing the module performs no configuration I/O.

## Source precedence

The user confirmed automatic local loading in this order, highest priority first:

1. Operating-system environment variables.
2. The project root `.env` file.
3. `Milestone 2/config.txt`, for Neo4j fields only.

Overrides apply per field. The legacy `URI`, `USERNAME`, `PASSWORD`, and `DATABASE` keys map to `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and `NEO4J_DATABASE`.

Missing automatic files are optional. An existing malformed or unreadable file raises a sanitized `ConfigurationError`, even if some settings would be overridden. `NEO4J_CONFIG_FILE` selects an alternative legacy file instead of the default; an explicitly selected file must exist and be readable.

An explicit blank overrides a lower-priority value. A blank `GROQ_API_KEY` means no API key. A blank `NEO4J_DATABASE` means the driver's/account's default database. Required Neo4j fields cannot be blank when other connection fields are supplied. When all Neo4j fields are absent or blank, `settings.neo4j` is `None`; partial configuration is an error, not a no-data result.

## Supported settings

| Name | Meaning | Default |
| --- | --- | --- |
| `NEO4J_URI` | Database connection URI; no embedded credentials | Legacy `URI`, otherwise unconfigured |
| `NEO4J_USERNAME` | Database username | Legacy `USERNAME` |
| `NEO4J_PASSWORD` | Database password | Legacy `PASSWORD` |
| `NEO4J_DATABASE` | Optional database name | Legacy `DATABASE`, otherwise `None` |
| `NEO4J_CONFIG_FILE` | Alternative legacy config file | `Milestone 2/config.txt` |
| `GROQ_API_KEY` | API credential | `None` |
| `F1_DATA_DIR` | M1 feature-source CSV directory | `Milestone 1/data` |
| `F1_MODEL_BUNDLE` | Final saved inference bundle | `Milestone 1/models/final_inference_models.joblib` |
| `F1_CACHE_DIR` | Rebuildable cache directory | `.cache` |
| `F1_LOG_DIR` | Application JSONL log directory | `logs` |

Paths resolve against the project root, independent of the working directory when an absolute root is provided. The default root is the repository containing this source checkout. Callers outside that layout must pass `project_root`. Relative explicit roots are resolved from the working directory. Files/directories are not created or checked for model/data contents during configuration loading; their consumers perform those checks later. Blank path settings are errors.

URI checks cover its basic structure, port syntax, and absence of embedded credentials. Supported transport, authentication, database existence, and connectivity are checked by the future database adapter, not by opening a connection here.

## Local setup

The existing ignored `Milestone 2/config.txt` works without creating a `.env` file. For API credentials or overrides, copy [.env.example](../.env.example) to the root `.env` if one does not already exist, then edit the local copy. Uncomment only settings you intend to override. Do not put credentials into the committed example.

[config/neo4j.example.txt](../config/neo4j.example.txt) documents the legacy format using placeholders. Keep real values in the ignored M2 `config.txt` or root `.env`. Do not overwrite the supplied local config as part of setup.

The `.env` parser supports:

- Single-line `KEY=VALUE` assignments, blank lines, and `#` comment lines.
- Optional `export ` before a key.
- Single- or double-quoted values; outer quotes are removed.
- Whitespace-prefixed inline comments on unquoted values and comments after closing quotes.
- Literal dollar signs and backslashes, including Windows paths. No variable expansion, command execution, escape decoding, or multiline values.

Quote passwords containing a space followed by `#` or significant outer spaces. A `#` within an unquoted word remains literal. Environment-variable passwords preserve their supplied characters. Keys are case-sensitive in `.env`; use the names in the table. Duplicate keys and malformed assignments are rejected. Unrelated well-formed keys are ignored.

The legacy M2 format deliberately retains its original semantics: case-insensitive keys, UTF-8/BOM support, trimmed whitespace, whole-line comments, and splitting at the first `=`. Quotes and inline `#` remain literal there. Duplicate keys are rejected; unrelated keys are ignored. Required fields are checked after merging, so higher-priority sources can complete a partial legacy file.

## Using the loader

```python
from f1_assistant.config import load_settings

settings = load_settings()

# Configuration presence does not establish service reachability.
neo4j_is_configured = settings.neo4j is not None
groq_is_configured = settings.groq.configured
```

For deterministic tests, `load_settings(project_root=temporary_root, environ={})` reads only files in that root and the supplied environment mapping, not the process environment.

Passwords and API keys are omitted from settings representations. Settings are private configuration: never send them to shared-record serialization, prompts, or turn logs, and do not use `dataclasses.asdict` to log them. Parsing/I/O errors omit values and raw paths and suppress underlying exception details.

An absent Groq key is supported and does not raise a configuration error. The future LLM/UI layer must show `API connection error` and its deterministic factual fallback. This loader does not implement that layer or claim a configured key is valid.

## Verification

From the repository root:

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) "src"
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v
```

Configuration tests use temporary files with synthetic credentials. They verify source precedence, file syntax, paths, absent/partial settings, redacted representations/errors, environment isolation, and import behavior. They do not contact external services.
