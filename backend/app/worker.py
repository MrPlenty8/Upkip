"""Background worker: python -m app.worker"""

import logging
import signal
import time

from app import jobs
from app.services import notify  # noqa: F401 - registers job handlers

log = logging.getLogger("upkeep.worker")
_running = True


def _stop(*_):
    global _running
    _running = False


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log.info("worker started")
    while _running:
        try:
            if not jobs.run_one():
                time.sleep(1)
        except Exception:
            log.exception("worker loop error")
            time.sleep(5)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
