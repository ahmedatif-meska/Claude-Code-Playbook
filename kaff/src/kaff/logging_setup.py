"""Rotating local logging. Events and errors only - never video, never frames."""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from .paths import log_dir

_FORMAT = "%(asctime)s %(levelname)-7s [%(name)s] %(message)s"


def setup_logging(debug: bool = False) -> logging.Logger:
    root = logging.getLogger()
    if root.handlers:
        return logging.getLogger("kaff")

    root.setLevel(logging.DEBUG if debug else logging.INFO)

    fh = RotatingFileHandler(
        log_dir() / "kaff.log", maxBytes=512_000, backupCount=3, encoding="utf-8"
    )
    fh.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(fh)

    if debug and sys.stderr is not None:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(sh)

    # MediaPipe/absl are chatty at import time; keep the log readable.
    logging.getLogger("absl").setLevel(logging.ERROR)
    return logging.getLogger("kaff")
