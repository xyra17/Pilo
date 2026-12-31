"""Prepare Pilo's three offline voice styles from a pinned public Kokoro release."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / ".local/pilo-voice"
BUNDLE = "kokoro-multi-lang-v1_1"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{BUNDLE}.tar.bz2"
DIGEST = "6875844c082121da6e448dcb1e7f22f579042589e48611907a7d4913e88bed62"
FILES = {
    "model.onnx",
    "tokens.txt",
    "lexicon-us-en.txt",
    "lexicon-zh.txt",
    "voices.bin",
    "phone-zh.fst",
    "date-zh.fst",
    "number-zh.fst",
    "LICENSE",
    "README.md",
}

# Public style table indices, in output speaker order. Each style is shared by both languages.
MIXES = {
    "star": {3: 0.25, 60: 0.38, 4: 0.21, 0: 0.16},
    "cloud": {4: 0.65, 16: 0.24, 0: 0.11},
    "pine": {60: 0.60, 8: 0.26, 4: 0.14},
}


def digest(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def prepare(archive: Path, target: Path = PACK):
    if digest(archive) != DIGEST:
        raise ValueError("语音包的 SHA-256 与发布记录不符，未安装。")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix="pilo-voice-") as tmp:
        temp = Path(tmp)
        stage = temp / "assets"
        stage.mkdir()
        # Do not unpack arbitrary archive paths, links, training assets or unused languages.
        allowed = {f"{BUNDLE}/{name}": name for name in FILES}
        with tarfile.open(archive, "r|bz2") as tar:
            for entry in tar:
                name = allowed.get(entry.name.removeprefix("./"))
                if not name or not entry.isfile():
                    continue
                with tar.extractfile(entry) as source, (stage / name).open("xb") as dest:
                    shutil.copyfileobj(source, dest, 1024 * 1024)
        if {p.name for p in stage.iterdir()} != FILES:
            raise ValueError("语音包缺少必要文件。")
        styles = stage / "voices.bin"
        table = np.fromfile(styles, dtype="<f4").reshape(103, 510, 256)
        with styles.open("wb") as out:
            for weights in MIXES.values():
                if abs(sum(weights.values()) - 1) > 1e-6:
                    raise ValueError("无效的声线权重")
                mixed = sum(table[idx] * part for idx, part in weights.items())
                out.write(mixed.astype("<f4").tobytes())
            # Kokoro validates the original table dimensions. Leave unused rows silent.
            out.truncate(table.nbytes)
        with (stage / "lexicon-us-en.txt").open("a", encoding="utf8") as lexicon:
            # The same English diphthongs in a Mandarin sentence and in "I'm Pilo".
            lexicon.write("\npilo p ˈ I l O\n")
        manifest = {
            "source": URL,
            "source_sha256": DIGEST,
            "model": "Kokoro 1.1-zh",
            "changes": "Pilo blends in rows 0–2, unused rows zeroed. Added Pilo to the US pronunciation dictionary.",
            "styles": MIXES,
            "sha256": {name: digest(stage / name) for name in sorted(FILES)},
        }
        (stage / "pilo.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        if target.exists():
            if target.is_symlink() or not (target / "pilo.json").is_file():
                raise ValueError("目标文件夹不是 Pilo 语音包，已保留。")
            target.rename(temp / "previous")
        try:
            stage.rename(target)
        except OSError:
            if (temp / "previous").exists():
                (temp / "previous").rename(target)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Use a local copy of the original tar.bz2")
    args = parser.parse_args()
    if args.archive:
        prepare(args.archive)
    else:
        with tempfile.TemporaryDirectory(prefix="pilo-voice-download-") as tmp:
            path = Path(tmp) / "voice.tar.bz2"
            subprocess.run(
                [
                    "/usr/bin/curl",
                    "--proto",
                    "=https",
                    "--fail",
                    "--location",
                    "--retry",
                    "2",
                    "--max-time",
                    "1800",
                    "--output",
                    str(path),
                    URL,
                ],
                check=True,
            )
            prepare(path)
    print("本机双语声音已准备好。", PACK)


if __name__ == "__main__":
    main()
