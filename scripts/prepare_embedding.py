"""Download the pinned public MiniLM model into the ignored workspace cache.

This is an explicit setup action, never an application import/startup action.
It does not use saved Hugging Face credentials or execute remote model code.
"""

import json
import os
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    os.environ["HF_HOME"] = str(root / ".cache/huggingface")
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from sentence_transformers import SentenceTransformer

    settings = json.loads((root / "config/embedding-model.json").read_text(encoding="utf-8"))
    model = SentenceTransformer(
        settings["model_id"], revision=settings["revision"], device=settings["device"],
        cache_folder=str(root / ".cache/huggingface/hub"), token=False,
        trust_remote_code=False, model_kwargs={"use_safetensors": True},
    )
    if model.get_sentence_embedding_dimension() != settings["embedding_dimension"]:
        raise RuntimeError("Pinned model embedding dimension does not match the manifest")
    print("Prepared", settings["model_id"], "at revision", settings["revision"])


if __name__ == "__main__":
    main()
