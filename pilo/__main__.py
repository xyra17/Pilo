"""Loopback-only entry point shared by the source and packaged macOS service."""

import os

import uvicorn

from .app import create_app


def main():
    uvicorn.run(
        create_app(),
        host="127.0.0.1",
        port=int(os.environ.get("PILO_PORT", "8765")),
        proxy_headers=False,
        access_log=False,
        ws="none",
    )


if __name__ == "__main__":
    main()
