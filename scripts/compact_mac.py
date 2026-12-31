"""Produce a small, signed macOS download without the optional neural voice weights."""

import hashlib
import platform
import plistlib
import shutil
import sys
import tempfile
from pathlib import Path

from bundle_mac import IDENTIFIER, OUTPUT, run, verify_members


def main():
    app = OUTPUT / "Pilo Standalone.app"
    run("codesign", "--verify", "--deep", "--strict", app)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if info["CFBundleIdentifier"] != IDENTIFIER or app.is_symlink():
        raise ValueError("Unexpected application")
    version = info["CFBundleShortVersionString"]
    name = f"Pilo-{version}-macOS-{platform.machine()}-compact.zip"
    with tempfile.TemporaryDirectory(dir=OUTPUT) as temp:
        root = Path(temp)
        dest = root / app.name
        # Preserve the full build. Fixed character samples and license notices stay in both builds.
        shutil.copytree(app, dest, symlinks=True, ignore=shutil.ignore_patterns("Actor", "pilo-voice"))
        run("codesign", "--force", "--sign", "-", "--identifier", IDENTIFIER, dest)
        archive = root / name
        run("ditto", "-c", "-k", "--norsrc", "--noextattr", "--keepParent", dest, archive)
        verify_members(archive)
        restored = root / "unpacked"
        run("ditto", "-x", "-k", archive, restored)
        run(sys.executable, "scripts/mac_smoke.py", restored / app.name, "--compact")
        with archive.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        archive.replace(OUTPUT / name)
        (OUTPUT / (name + ".sha256")).write_text(f"{digest}  {name}\n")
        print(f"PASS  {name}  {digest}")


if __name__ == "__main__":
    main()
