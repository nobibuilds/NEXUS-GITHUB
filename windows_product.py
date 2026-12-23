"""Windowed boot entry. Keep freeze_support before Qt or any worker initialization."""
import multiprocessing
import os
import sys
import tempfile
from pathlib import Path


def launch():
    from core.paths import data_dir
    base = data_dir()
    for child in ("config", "memory", "logs", "reports", "uploads"):
        (base / child).mkdir(parents=True, exist_ok=True)
    os.chdir(base)
    import logging
    from logging.handlers import RotatingFileHandler
    from core.privacy import redact

    log = logging.getLogger("nexus")
    log.setLevel(logging.INFO)
    log.addHandler(RotatingFileHandler(base/"logs"/f"session-{os.getpid()%8}.log",
                                       maxBytes=512000, backupCount=1, encoding="utf-8"))

    class Stream:
        encoding = "utf-8"

        def write(self, text):
            if text.strip():
                log.info(redact(text.rstrip()))
            return len(text)

        def flush(self):
            for handler in log.handlers:
                handler.flush()

        def isatty(self):
            return False

    sys.stdout = sys.stderr = Stream()
    if "--self-test" in sys.argv:
        from core.product_check import run
        run()
        return
    import main
    main.main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    testing = "--self-test" in sys.argv
    if testing:
        scratch = tempfile.TemporaryDirectory(prefix="NexusValidation-")
        os.environ["LOCALAPPDATA"] = scratch.name
    try:
        launch()
    except Exception:
        import traceback
        traceback.print_exc()
        if testing:
            report = Path(tempfile.gettempdir()) / f"NEXUS-check-{os.getpid()}.json"
            if not report.exists():
                import json
                report.write_text(json.dumps({"error": traceback.format_exc()}), encoding="utf8")
        if not testing:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "Startup failed. Check %LOCALAPPDATA%\\NEXUS\\logs.",
                                              "NEXUS", 16)
        raise SystemExit(1)
    finally:
        if testing:
            # Release the file handle before Windows removes the test profile.
            import logging
            logging.shutdown()
