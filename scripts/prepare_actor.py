"""Build the isolated, relocatable offline voice runtime for Apple Silicon."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / ".local/pilo-actor"
MANIFEST = ROOT / "pilo/voices/model.json"
RUNTIME = ROOT / "scripts/actor-requirements.txt"
CPYTHON = "3.12.14"
MODEL = json.loads(MANIFEST.read_text())


def sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def valid(path, details):
    return (
        path.is_file()
        and not path.is_symlink()
        and path.stat().st_size == details["bytes"]
        and sha(path) == details["sha256"]
    )


def install_model(folder: Path, local: Path | None):
    for name, details in MODEL["files"].items():
        dest = folder / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if local:
            source = local / name
            if not valid(source, details):
                raise ValueError(f"语音模型文件校验失败 {name}")
            shutil.copyfile(source, dest)
        else:
            url = f"https://huggingface.co/{MODEL['id']}/resolve/{MODEL['revision']}/{name}"
            subprocess.run(
                [
                    "/usr/bin/curl",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--fail",
                    "--location",
                    "--retry",
                    "3",
                    "--max-time",
                    "3600",
                    "--output",
                    str(dest),
                    url,
                ],
                check=True,
            )
        if not valid(dest, details):
            raise ValueError(f"语音模型文件校验失败 {name}")


def install_runtime(staging: Path, work: Path):
    # A fresh python-build-standalone distribution, never a copy of the user's site-packages.
    python_root = work / "python"
    subprocess.run(
        ["uv", "python", "install", CPYTHON, "--install-dir", str(python_root), "--no-bin"], check=True
    )
    src = python_root / f"cpython-{CPYTHON}-macos-aarch64-none"
    executable = staging / "bin/python3.12"
    executable.parent.mkdir()
    shutil.copy2(src / "bin/python3.12", executable)
    stdlib = staging / "lib/python3.12"
    shutil.copytree(
        src / "lib/python3.12",
        stdlib,
        ignore=shutil.ignore_patterns(
            "site-packages",
            "__pycache__",
            "*.pyc",
            "idlelib",
            "tkinter",
            "turtledemo",
            "ensurepip",
            "_tkinter*.so",
            "config-*",
        ),
    )
    site = stdlib / "site-packages"
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(executable),
            "--target",
            str(site),
            "--only-binary",
            ":all:",
            "--link-mode",
            "copy",
            "-r",
            str(RUNTIME),
        ],
        check=True,
    )
    # Nothing in this pack should depend on an absolute shebang, a source checkout or path injection.
    shutil.rmtree(site / "bin", ignore_errors=True)
    for p in tuple(staging.rglob("__pycache__")):
        if p.exists():
            shutil.rmtree(p)
    for p in staging.rglob("*"):
        if p.is_symlink() or p.suffix in {".db", ".key", ".log", ".pth", ".pyc"}:
            raise ValueError(f"意外的运行环境文件 {p.name}")
    subprocess.run(
        [
            str(executable),
            "-I",
            "-B",
            "-c",
            "import mlx.core, numpy; from mlx_audio.tts.utils import load_model",
        ],
        cwd=work,
        env={**os.environ, "HF_HUB_OFFLINE": "1"},
        check=True,
    )


def verify(folder: Path):
    if folder.is_symlink():
        return False
    try:
        stamp = json.loads((folder / "installed.json").read_text())
        if stamp.get("model") != sha(MANIFEST) or stamp.get("runtime") != sha(RUNTIME):
            return False
        if any(not valid(folder / "model" / k, v) for k, v in MODEL["files"].items()):
            return False
        expected = stamp["files"]
        present = {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()}
        return present == set(expected) | {"installed.json"} and all(
            not (folder / k).is_symlink() and sha(folder / k) == v for k, v in expected.items()
        )
    except (ValueError, KeyError, TypeError, OSError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, help="Use an existing copy of the pinned public model")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit("动画配音需要使用 Apple 芯片的 Mac。")
    if verify(DEST):
        print("PASS  本机动画声线和运行环境通过校验。")
        return
    if args.verify:
        raise SystemExit("没有找到完整的动画声线，请运行 scripts/prepare_actor.py。")
    DEST.parent.mkdir(exist_ok=True)
    if DEST.exists() and (DEST.is_symlink() or not (DEST / "installed.json").is_file()):
        raise SystemExit("目标不是 Pilo 的语音目录，已保留。")
    with tempfile.TemporaryDirectory(dir=DEST.parent, prefix="actor-setup-") as tmp:
        work = Path(tmp)
        stage = work / "ready"
        stage.mkdir()
        install_runtime(stage, work)
        install_model(stage / "model", args.model_dir)
        stamp = {
            "model": sha(MANIFEST),
            "runtime": sha(RUNTIME),
            "files": {str(p.relative_to(stage)): sha(p) for p in sorted(stage.rglob("*")) if p.is_file()},
        }
        (stage / "installed.json").write_text(json.dumps(stamp, indent=2) + "\n")
        if not verify(stage):
            raise ValueError("语音包校验失败")
        if DEST.exists():
            DEST.rename(work / "old")
        try:
            stage.rename(DEST)
        except OSError:
            if (work / "old").exists():
                (work / "old").rename(DEST)
            raise
    print("PASS  本机动画声线已就绪。")


if __name__ == "__main__":
    main()
