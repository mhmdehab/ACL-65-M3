"""Verify Stage 1 locally. No database or LLM API calls are made.

Run with the installed project environment. --embedding also exercises the
pinned MiniLM model from the local cache, without downloading anything.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib
from importlib import metadata
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]


def run(*args: str) -> None:
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def check_lock() -> dict[str, str]:
    from packaging.utils import parse_wheel_filename

    lock = ROOT / "requirements/windows-py312-cpu.lock"
    pins = dict(re.findall(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)",
                           lock.read_text(encoding="utf-8"), flags=re.MULTILINE))
    for name, url in re.findall(r"^([A-Za-z0-9_.-]+) @ ([^\s\\]+)",
                               lock.read_text(encoding="utf-8"), flags=re.MULTILINE):
        _, version, _, _ = parse_wheel_filename(Path(unquote(urlsplit(url).path)).name)
        pins[name] = str(version)
    if not pins:
        raise RuntimeError("Dependency lock is missing exact package pins")
    for name, expected in pins.items():
        actual = metadata.version(name)
        if actual != expected:
            raise RuntimeError(f"Locked version mismatch for {name}: {actual} != {expected}")
    return pins


def smoke_dependencies() -> dict[str, str]:
    names = (
        "numpy", "pandas", "scipy", "sklearn", "joblib", "shap", "neo4j",
        "matplotlib", "networkx", "streamlit", "sentence_transformers", "torch", "groq",
    )
    for name in names:
        importlib.import_module(name)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import networkx as nx
    import numpy as np
    import shap
    import torch
    from groq import Groq
    from streamlit.testing.v1 import AppTest

    if torch.version.cuda is not None:
        raise RuntimeError("This lock must use the confirmed CPU PyTorch build")
    assert torch.equal(torch.tensor([1.0, 2.0]) * 2, torch.tensor([2.0, 4.0]))

    figure = plt.figure()
    nx.draw(nx.path_graph(3), with_labels=True)
    graph_png = io.BytesIO()
    figure.savefig(graph_png, format="png")
    assert graph_png.getvalue().startswith(b"\x89PNG")
    plt.close(figure)

    explanation = shap.Explanation(values=np.array([0.2, -0.1]), base_values=0.0,
                                   data=np.array([1.0, 2.0]), feature_names=["a", "b"])
    shap.plots.waterfall(explanation, show=False)
    shap_png = io.BytesIO()
    plt.gcf().savefig(shap_png, format="png")
    assert shap_png.getvalue().startswith(b"\x89PNG")
    plt.close("all")

    app = AppTest.from_string("import streamlit as st\nst.write('Stage 1 setup check')").run()
    assert not app.exception, "Streamlit dependency smoke app failed"
    with Groq(api_key="stage1-synthetic-offline-key"):
        pass
    return {"imports": "passed", "torch_cpu": "passed", "graph_plot": "passed",
            "shap_plot": "passed", "streamlit_smoke": "passed", "groq_client_offline": "passed"}


def smoke_embedding() -> dict[str, object]:
    # Keep caches inside the workspace and avoid sending saved HF credentials.
    os.environ["HF_HOME"] = str(ROOT / ".cache/huggingface")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from sentence_transformers import SentenceTransformer
    import numpy as np

    settings = json.loads((ROOT / "config/embedding-model.json").read_text(encoding="utf-8"))
    model = SentenceTransformer(
        settings["model_id"], revision=settings["revision"], device="cpu",
        cache_folder=str(ROOT / ".cache/huggingface/hub"), local_files_only=True,
        token=False, trust_remote_code=False, model_kwargs={"use_safetensors": True},
    )
    values = model.encode(["Who was on the race podium?", "Which drivers entered the season?"],
                          normalize_embeddings=True, show_progress_bar=False)
    assert values.shape == (2, settings["embedding_dimension"])
    assert np.isfinite(values).all()
    np.testing.assert_allclose(np.linalg.norm(values, axis=1), 1.0, atol=1e-5)
    return {"status": "passed", "model_id": settings["model_id"],
            "revision": settings["revision"], "shape": list(values.shape)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedding", action="store_true", help="Also check cached MiniLM offline")
    parser.add_argument("--report", type=Path, default=ROOT / ".cache/stage1/check-report.json")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError("Stage 1 lock targets Windows x64 and CPython 3.12")

    # Apply cache/offline settings before third-party imports in all modes.
    os.environ["HF_HOME"] = str(ROOT / ".cache/huggingface")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["MPLCONFIGDIR"] = str(ROOT / ".cache/matplotlib")
    run("-m", "pip", "check")
    pins = check_lock()
    run("-m", "pytest", "-q")
    smoke = smoke_dependencies()

    from f1_assistant.config import load_settings
    with tempfile.TemporaryDirectory() as temporary:
        settings = load_settings(project_root=temporary, environ={})
        assert settings.neo4j is None and not settings.groq.configured
    fixture = json.loads((ROOT / "tests/fixtures/synthetic_inference_baseline.json").read_text(encoding="utf-8"))
    artifact = ROOT / "Milestone 1/models/final_inference_models.joblib"
    assert hashlib.sha256(artifact.read_bytes()).hexdigest() == fixture["artifact_sha256"]

    report = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(), "platform": "Windows x64 / CPU",
        "lock_sha256": hashlib.sha256((ROOT / "requirements/windows-py312-cpu.lock").read_bytes()).hexdigest(),
        "locked_packages": pins, "pip_check": "passed", "pytest": "passed",
        "dependency_smoke": smoke, "empty_configuration": "passed",
        "artifact_sha256": fixture["artifact_sha256"],
        "synthetic_inference_regression": "passed in pytest; not historical parity",
        "embedding": smoke_embedding() if args.embedding else {"status": "not_requested"},
        "database_and_llm_api_calls": "not attempted",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Stage 1 checks passed. Report:", args.report)


if __name__ == "__main__":
    main()
