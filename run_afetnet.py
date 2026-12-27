"""PyInstaller giriş noktası — AFETNET-Lite masaüstü uygulamasını başlatır."""

import os, sys

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from pathlib import Path
import traceback

try:
    from src.app_tk import main

    if __name__ == "__main__":
        main()
except Exception:
    log_dir = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent
    )
    (log_dir / "afetnet_crash.log").write_text(traceback.format_exc(), encoding="utf-8")
    raise
