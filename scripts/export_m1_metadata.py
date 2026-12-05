"""Export or check the versioned M1 inference metadata (no fitting, no source writes).

    python scripts/export_m1_metadata.py           # write artifacts/m1_inference_metadata.json
    python scripts/export_m1_metadata.py --check   # regenerate and compare with the committed file

Global SHAP uses the NN permutation explainer on 779 rows (about two minutes on CPU).
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from f1_assistant.config import load_settings  # noqa: E402
from f1_assistant.prediction.artifacts import load_inference_models  # noqa: E402
from f1_assistant.prediction.metadata import METADATA_PATH, build_metadata, dumps, load_metadata  # noqa: E402
from f1_assistant.preprocessing.features import build_feature_tables  # noqa: E402
from f1_assistant.preprocessing.sources import load_source_tables  # noqa: E402

FLOAT_TOLERANCE = 1e-9


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def differences(expected: object, actual: object, where: str = "$") -> list[str]:
    """Exact comparison except floats, which may differ by FLOAT_TOLERANCE."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        if list(expected) != list(actual):
            return [f"{where}: keys differ"]
        return [d for key in expected for d in differences(expected[key], actual[key], f"{where}.{key}")]
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f"{where}: lengths differ"]
        return [d for i, (e, a) in enumerate(zip(expected, actual)) for d in differences(e, a, f"{where}[{i}]")]
    if isinstance(expected, float) or isinstance(actual, float):
        if (isinstance(expected, (int, float)) and isinstance(actual, (int, float))
                and math.isclose(expected, actual, rel_tol=0, abs_tol=FLOAT_TOLERANCE)):
            return []
        return [f"{where}: {expected!r} != {actual!r}"]
    return [] if expected == actual else [f"{where}: {expected!r} != {actual!r}"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare instead of writing")
    args = parser.parse_args()
    settings = load_settings()
    tables = build_feature_tables(load_source_tables(settings.paths.data_dir))
    models = load_inference_models(settings.paths.model_bundle)
    metadata = build_metadata(tables, models, bundle_path=_relative(settings.paths.model_bundle),
                              data_dir=_relative(settings.paths.data_dir))
    target = ROOT / METADATA_PATH
    if args.check:
        problems = differences(load_metadata(target), metadata)
        for problem in problems[:50]:
            print("MISMATCH", problem)
        print("PASS: committed metadata reproduced" if not problems else f"FAIL: {len(problems)} differences")
        return 1 if problems else 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dumps(metadata), encoding="utf-8")
    print(f"Wrote {_relative(target)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
