"""Frozen-app entrypoint.

PyInstaller runs its entry script as __main__, which breaks the package-relative
imports in kaff/main.py. This thin launcher imports the package properly.
"""
from kaff.main import main

if __name__ == "__main__":
    raise SystemExit(main())
