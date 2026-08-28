import logging
import logging.handlers
import os
import traceback

LOG_DIR = os.path.join(os.getcwd(), "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_PATH = os.path.join(LOG_DIR, "app.log")

def setup_logging(level=logging.INFO):
    logger = logging.getLogger()
    logger.setLevel(level)

    # Rotating file handler
    fh = logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=5_242_880, backupCount=3, encoding='utf-8')
    fh.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    # Console handler
    ch = logging.StreamHandler()
    ch.setLevel(level)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    logger.info("Logging initialized, path=%s", LOG_PATH)

def log_exception(exc: Exception, context: str = None) -> str:
    logger = logging.getLogger()
    msg = f"Exception: {exc!r}"
    if context:
        msg = f"{context} - {msg}"
    logger.exception(msg)

    # append traceback explicitly
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write("\n--- TRACEBACK ---\n")
        traceback.print_exc(file=f)
        f.write("\n")

    return LOG_PATH

def read_recent_logs(limit_bytes: int = 20000) -> str:
    try:
        with open(LOG_PATH, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            to_read = min(size, limit_bytes)
            f.seek(max(0, size - to_read))
            data = f.read().decode('utf-8', errors='replace')
        return data
    except FileNotFoundError:
        return ""
