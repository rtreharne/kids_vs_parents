from __future__ import annotations

import logging
from pathlib import Path

from django.conf import settings

from config.celery import app as celery_app

logger = logging.getLogger(__name__)

_PAUSE_FLAG_FILENAME = ".background_jobs_paused"


def _pause_flag_path() -> Path:
    return Path(settings.BASE_DIR) / _PAUSE_FLAG_FILENAME


def background_jobs_paused() -> bool:
    return _pause_flag_path().exists()


def set_background_jobs_paused(paused: bool) -> bool:
    flag_path = _pause_flag_path()
    if paused:
        flag_path.write_text("paused\n", encoding="utf-8")
    elif flag_path.exists():
        flag_path.unlink()
    return background_jobs_paused()


def purge_background_queue() -> int:
    try:
        purged = celery_app.control.purge()
        return int(purged or 0)
    except Exception as exc:  # pragma: no cover
        logger.warning("Unable to purge celery queue: %s", exc)
        return 0


def pause_and_purge_background_jobs() -> dict:
    paused = set_background_jobs_paused(True)
    purged = purge_background_queue()
    return {"paused": paused, "purged": purged}
