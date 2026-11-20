"""Area-check analysis worker - the `worker` service in docker compose.

    python -m app.worker

Takes submissions off the queue (see services/area_analysis) and sends their
photos to the local vision model. AREA_CHECK_WORKER_CONCURRENCY threads each
work on one submission at a time; raise it if the model server keeps up, or
run a second `worker` container - jobs are claimed with SKIP LOCKED, so the
two never collide. Stopping the worker loses nothing: a job in progress goes
back on the queue when its lease runs out.
"""

import signal
import threading

import structlog

from app.ai import get_vision_extractor
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.services import area_analysis
from app.storage import get_storage

log = structlog.get_logger(__name__)

IDLE_SECONDS = 2.0
ERROR_SECONDS = 10.0


def run_one() -> bool:
    """Claims and analyses one job. False when the queue is empty."""
    with get_sessionmaker()() as db:
        job_id = area_analysis.claim_next(db)
        if job_id is None:
            return False
        area_analysis.process(db, get_storage(), job_id, get_vision_extractor())
        return True


def loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            worked = run_one()
        except Exception as exc:
            # The database is away, or not migrated yet (the worker starts
            # before ./run.sh applies migrations). Say so in one line, wait,
            # carry on - a traceback every few seconds helps nobody.
            reason = str(exc).splitlines()[0][:200] if str(exc) else ""
            log.warning("area_worker_waiting", error=type(exc).__name__, reason=reason)
            stop.wait(ERROR_SECONDS)
            continue
        if not worked:
            stop.wait(IDLE_SECONDS)


def main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    threads = [
        threading.Thread(target=loop, args=(stop,), name=f"area-worker-{n}", daemon=True)
        for n in range(settings.area_check_worker_concurrency)
    ]
    log.info(
        "area_worker_started",
        concurrency=len(threads),
        model=settings.ai_vlm_model if settings.ai_enabled else None,
    )
    for thread in threads:
        thread.start()
    stop.wait()
    log.info("area_worker_stopping")
    for thread in threads:
        thread.join(timeout=settings.area_check_analysis_timeout_seconds + 5)


if __name__ == "__main__":
    main()
