"""Verify locked wheels in a new environment using only local distributions.

Run resolve_dependencies.py first to prepare the lock, wheelhouse, and model.
The new environment is retained under .cache/stage1 for inspection.
"""

from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

from packaging.utils import parse_wheel_filename


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    work = root / ".cache/stage1"
    wheelhouse = work / "wheelhouse"
    lock = root / "requirements/windows-py312-cpu.lock"
    content = lock.read_text(encoding="utf-8")

    def local_pin(match: re.Match[str]) -> str:
        name, url = match.groups()
        _, version, _, _ = parse_wheel_filename(Path(unquote(urlsplit(url).path)).name)
        return f"{name}=={version}"

    # Preserve the same exact version and distribution hashes while replacing
    # the CPU wheel's remote URL with its local-wheelhouse version requirement.
    offline = re.sub(r"(?m)^([A-Za-z0-9_.-]+) @ ([^\s\\]+)", local_pin, content)
    offline = re.sub(r"(?m)^--(?:extra-)?index-url[^\n]*\n", "", offline)
    if re.search(r"(?m)^[^#\s]+\s+@", offline):
        raise RuntimeError("Unexpected direct reference remains in the offline lock")
    work.mkdir(parents=True, exist_ok=True)
    offline_lock = work / "offline.lock"
    offline_lock.write_text(offline, encoding="utf-8")
    clean = Path(tempfile.mkdtemp(prefix="clean-env-", dir=work))
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(clean)], check=True)
    python = clean / "Scripts/python.exe"
    subprocess.run([
        sys.executable, "-m", "pip", "--isolated", "--python", str(python), "install",
        "--no-index", "--find-links", str(wheelhouse), "--require-hashes", "--only-binary=:all:",
        "-r", str(offline_lock),
    ], cwd=root, check=True)
    wheels = list((root / "dist").glob("f1_graph_rag_assistant-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError("Build exactly one project wheel before the clean-install check")
    subprocess.run([str(python), "-m", "pip", "--isolated", "install", "--no-index",
                    "--no-deps", str(wheels[0])], cwd=root, check=True)
    subprocess.run([str(python), "scripts/check_stage1.py", "--embedding",
                    "--report", str(work / "clean-install-report.json")], cwd=root, check=True)
    print("Clean offline installation verified in", clean)


if __name__ == "__main__":
    main()
