"""Entry for the self-contained macOS runtime. Keep the signed bundle read-only."""

import os
from pathlib import Path

from pilo.__main__ import main

if __name__ == "__main__":
    os.umask(0o077)
    os.environ.setdefault("PILO_PORT", "18769")
    os.environ.setdefault("PILO_DATA_DIR", str(Path.home() / "Library/Application Support/Pilo Standalone"))
    main()
