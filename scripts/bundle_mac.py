"""Build a relocatable personal macOS app from curated assets and a frozen service."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from importlib.metadata import distributions
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pilo.actor import CAST, CLIP_FOLDERS

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "artifacts"
WORK = ROOT / "build/packaging"
IDENTIFIER = "local.pilo.standalone"
VOICE = ROOT / ".local/pilo-voice"
ACTOR = ROOT / ".local/pilo-actor"


def run(*cmd):
    subprocess.run(cmd, check=True, cwd=ROOT)


def freeze():
    if not (VOICE / "pilo.json").is_file():
        run(sys.executable, "scripts/prepare_voice.py")
    manifest = json.loads((VOICE / "pilo.json").read_text())
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--log-level",
        "WARN",
        "--name",
        "PiloService",
        "--onedir",
        "--paths",
        str(ROOT),
        "--workpath",
        str(WORK / "obj"),
        "--distpath",
        str(WORK / "dist"),
        "--specpath",
        str(WORK),
    ]
    for source in (
        "pilo/persona/identity.md",
        "pilo/persona/boundaries.md",
        "web/dist",
        "pilo/actor_worker.py",
    ):
        path = ROOT / source
        args.extend(["--add-data", f"{path}:{source if path.is_dir() else Path(source).parent}"])
    # Only the synthetic cast and the reviewed script enter the app.
    bank = ROOT / "pilo/voices"
    lines = json.loads((bank / "lines.json").read_text())
    for name in [
        "lines.json",
        "model.json",
        *(f"{voice}.{suffix}" for voice in CAST for suffix in ("wav", "json")),
        *(f"{folder}/{key}.wav" for folder in CLIP_FOLDERS for key in lines),
    ]:
        sample = bank / name
        if not sample.is_file() or sample.is_symlink() or not sample.resolve().is_relative_to(bank):
            raise ValueError(f"Unexpected voice line {name}")
        args.extend(["--add-data", f"{sample}:{sample.parent.relative_to(ROOT)}"])
    # Include only model resources, never the rest of the local build cache.
    from prepare_voice import FILES, digest

    for name in sorted(FILES | {"pilo.json"}):
        path = VOICE / name
        if path.is_symlink() or (name != "pilo.json" and digest(path) != manifest["sha256"][name]):
            raise ValueError(f"Unexpected voice resource {name}")
        args.extend(["--add-data", f"{path}:pilo-voice"])
    args.extend(["--collect-binaries", "sherpa_onnx"])
    for executable in ("PiloCompanion", "pilo-calendar", "pilo-vision"):
        args.extend(["--add-binary", f"{ROOT / 'build' / executable}:build"])
    for library in ("docx", "pptx", "reportlab"):
        args.extend(["--collect-data", library])
    args.extend(
        [
            "--copy-metadata",
            "mcp",
            "--collect-submodules",
            "uvicorn",
            "--hidden-import",
            "multipart",
            "--hidden-import",
            "python_multipart",
        ]
    )
    for name in ("pytest", "tkinter", "IPython"):
        args.extend(["--exclude-module", name])
    run(*args, ROOT / "scripts/mac_service.py")


def notices(folder):
    """Preserve third party notices without copying dependency trees or configuration."""
    folder.mkdir()
    for package in distributions():
        name = package.metadata["Name"]
        for item in package.files or ():
            if ".dist-info/" not in str(item) or not item.name.upper().startswith(
                ("LICENSE", "COPYING", "NOTICE", "OFL")
            ):
                continue
            path = Path(package.locate_file(item))
            if path.is_file():
                dest = folder / name / Path(*item.parts[1:])
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(path, dest)
    web = ROOT / "web"
    packages = json.loads((web / "package-lock.json").read_text())["packages"]
    for key, meta in packages.items():
        if not key.startswith("node_modules/") or meta.get("dev") or ".." in Path(key).parts:
            continue
        for item in (web / key).glob("*"):
            if (
                item.is_file()
                and not item.is_symlink()
                and item.name.lower().startswith(("license", "copying", "notice", "ofl"))
            ):
                dependency = key.removeprefix("node_modules/").replace("/node_modules/", "--")
                dest = folder / "Web" / dependency / item.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(item, dest)
    python_license = Path(sys.base_prefix) / "lib" / ("python" + sysconfig_version()) / "LICENSE.txt"
    if python_license.exists():
        shutil.copyfile(python_license, folder / "Python-LICENSE.txt")
    shutil.copyfile(web / "ARTWORK.md", folder / "ARTWORK.md")
    (folder / "Kokoro").mkdir()
    for name in ("LICENSE", "README.md", "pilo.json"):
        shutil.copyfile(VOICE / name, folder / "Kokoro" / name)
    qwen = folder / "Qwen3-TTS"
    qwen.mkdir()
    shutil.copyfile(VOICE / "LICENSE", qwen / "LICENSE")
    shutil.copyfile(ACTOR / "model/README.md", qwen / "README.md")
    for name in ("model.json", *(f"{voice}.json" for voice in CAST)):
        shutil.copyfile(ROOT / "pilo/voices" / name, qwen / name)


def sysconfig_version():
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def assemble(app):
    contents = app / "Contents"
    binary = contents / "MacOS" / "Pilo"
    binary.parent.mkdir(parents=True)
    resources = contents / "Resources"
    resources.mkdir()
    info = plistlib.loads((ROOT / "desktop/Info.plist").read_bytes())
    info["CFBundleIdentifier"] = IDENTIFIER
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    shutil.copy2(ROOT / "build/Pilo.icns", resources / "Pilo.icns")
    shutil.copytree(WORK / "dist/PiloService", resources / "Runtime", symlinks=True)
    shutil.copytree(ACTOR, resources / "Actor")
    notices(resources / "Notices")
    run("swiftc", "-O", "-D", "PILO_STANDALONE", "desktop/Launcher.swift", "-o", binary)
    run("codesign", "--force", "--sign", "-", "--identifier", IDENTIFIER, app)
    run("codesign", "--verify", "--deep", "--strict", app)
    return info["CFBundleShortVersionString"]


def verify_members(archive):
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            path = Path(name)
            if path.is_absolute() or path.parts[0] != "Pilo Standalone.app" or ".." in path.parts:
                raise ValueError(f"Unexpected member {name}")
            if {".data", ".git", ".env", ".venv", "node_modules", ".DS_Store"} & set(path.parts):
                raise ValueError(f"Sensitive or build-only path {name}")
            if path.suffix.lower() in {
                ".pilo",
                ".db",
                ".sqlite",
                ".sqlite3",
                ".pem",
                ".key",
                ".log",
            } and not name.endswith("/certifi/cacert.pem"):
                raise ValueError(f"Unexpected private file type {name}")
        if z.testzip():
            raise ValueError("Archive checksum failure")


def main():
    if sys.platform != "darwin":
        raise SystemExit("请在 macOS 上运行。")
    OUTPUT.mkdir(exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    run("zsh", "scripts/build-mac.sh", "--resources")
    run(sys.executable, "scripts/prepare_actor.py", "--verify")
    if not (ROOT / "web/dist/index.html").exists():
        raise SystemExit("请先运行前端构建。")
    freeze()
    with tempfile.TemporaryDirectory(prefix="pilo-assembly-", dir=OUTPUT) as staging:
        base = Path(staging)
        app = base / "Pilo Standalone.app"
        version = assemble(app)
        archive = base / f"Pilo-{version}-macOS-{platform.machine()}.zip"
        run("ditto", "-c", "-k", "--norsrc", "--noextattr", "--keepParent", app, archive)
        verify_members(archive)
        # Exercise the copy a user will actually unpack, away from the checkout.
        with tempfile.TemporaryDirectory(prefix="pilo-relocated-") as copy:
            run("ditto", "-x", "-k", archive, copy)
            run(sys.executable, "scripts/mac_smoke.py", str(Path(copy) / "Pilo Standalone.app"))
        dest = OUTPUT / app.name
        if dest.exists():
            metadata = plistlib.loads((dest / "Contents/Info.plist").read_bytes())
            if metadata.get("CFBundleIdentifier") != IDENTIFIER or dest.is_symlink():
                raise ValueError("Refusing to replace an unrelated app")
            dest.rename(base / "previous.app")
        app.rename(dest)
        target = OUTPUT / archive.name
        os.replace(archive, target)
        with target.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        target.with_suffix(".zip.sha256").write_text(f"{digest}  {target.name}\n")
        print(f"PASS  {target.name}   {target.stat().st_size / (1024 * 1024):.1f} MiB   {digest}")


if __name__ == "__main__":
    main()
