"""Explicit network setup for the confirmed Windows/Python 3.12 CPU target.

Resolve/install the hashed lock, cache its wheels, and prepare the pinned public
embedding model. This script never contacts Neo4j or the Groq API.
"""

import argparse
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def run(*args: str) -> None:
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume-downloads", action="store_true",
                        help="Use the existing lock/install and resume wheel/model downloads only")
    args = parser.parse_args()
    if not args.resume_downloads:
        run("-m", "piptools", "compile", "pyproject.toml", "--extra", "dev",
            "--generate-hashes", "--allow-unsafe", "--resolver", "backtracking",
            "--no-build-isolation", "--index-url", "https://pypi.org/simple",
            "--constraint", "requirements/artifact-constraints.txt",
            "--constraint", "requirements/platform-constraints.txt",
            "--output-file", "requirements/windows-py312-cpu.lock",
            "--cache-dir", ".cache/pip-tools",
            "--pip-args", "--cache-dir .cache/pip --disable-pip-version-check")
        run("-m", "pip", "--isolated", "install", "--require-hashes", "--only-binary=:all:",
            "--cache-dir", ".cache/pip", "-r", "requirements/windows-py312-cpu.lock")
        run("-m", "pip", "--isolated", "install", "--no-index", "--no-deps",
            "--no-build-isolation", "--cache-dir", ".cache/pip", "-e", ".")
    run("-m", "pip", "--isolated", "download", "--require-hashes", "--only-binary=:all:",
        "--cache-dir", ".cache/pip", "--dest", ".cache/stage1/wheelhouse",
        "-r", "requirements/windows-py312-cpu.lock")
    run("scripts/prepare_embedding.py")
    print("Dependency lock, local wheels, and embedding cache are ready for verification.")


if __name__ == "__main__":
    main()
