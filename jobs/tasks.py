from celery import shared_task
from django.conf import settings

from jobs.control import background_jobs_paused
from podcast.services import generate_episode
from quiz.models import Game
from quiz.services import ensure_buffer
from quiz.services import prefill_game_buffer


@shared_task
def refill_question_buffer() -> dict:
    if not settings.ENABLE_BACKGROUND_CELERY:
        return {"disabled": True}
    if background_jobs_paused():
        return {"paused": True}

    created = {
        "kid_6_9": ensure_buffer("kid", "6-9"),
        "kid_10_13": ensure_buffer("kid", "10-13"),
        "parent": ensure_buffer("parent", None),
    }
    return created


@shared_task(bind=True, max_retries=3)
def generate_podcast_episode(self, title_hint: str | None = None, duration_target_min: int = 20) -> str:
    try:
        episode = generate_episode(title_hint=title_hint, duration_target_min=duration_target_min)
        return str(episode.id)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=10)


@shared_task(bind=True, max_retries=1)
def prefill_game_question_buffer(self, game_id: str, target_per_audience: int = 3) -> dict:
    if not settings.ENABLE_BACKGROUND_CELERY:
        return {"kid": 0, "parent": 0, "skipped": "disabled"}
    if background_jobs_paused():
        return {"kid": 0, "parent": 0, "skipped": "paused"}

    game = Game.objects.filter(id=game_id).first()
    if not game:
        return {"kid": 0, "parent": 0, "skipped": "game_not_found"}
    if game.status != "active":
        return {"kid": 0, "parent": 0, "skipped": "game_not_active"}
    try:
        return prefill_game_buffer(game, target_per_audience=target_per_audience)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=2)
