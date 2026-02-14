from __future__ import annotations

import json
import logging

from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from jobs.control import pause_and_purge_background_jobs, set_background_jobs_paused
from jobs.tasks import generate_podcast_episode
from podcast.models import PodcastEpisode
from podcast.services import episode_to_dict
from quiz.models import Game
from quiz.services import (
    GameExpiredError,
    advance_turn,
    clear_question_cache,
    create_game,
    end_game,
    game_to_dict,
    list_available_topics,
    prefetch_next_turn_question,
    result_to_dict,
    reveal_answer,
    update_game_topics,
)

logger = logging.getLogger(__name__)


@require_GET
def home(request: HttpRequest) -> HttpResponse:
    try:
        set_background_jobs_paused(False)
    except Exception as exc:  # pragma: no cover
        logger.warning("Unable to resume background jobs on refresh: %s", exc)
    try:
        clear_question_cache()
    except Exception as exc:  # pragma: no cover
        logger.warning("Unable to clear question cache on refresh: %s", exc)
    return render(request, "web/index.html")


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


@csrf_exempt
@require_POST
def background_pause(request: HttpRequest) -> JsonResponse:
    payload = pause_and_purge_background_jobs()
    return JsonResponse(payload, status=200)


def _get_session_token(request: HttpRequest) -> str:
    if "game_session_token" not in request.session:
        if not request.session.session_key:
            request.session.create()
        request.session["game_session_token"] = request.session.session_key
    return request.session["game_session_token"]


@csrf_exempt
@require_POST
def games_create(request: HttpRequest) -> JsonResponse:
    body = json.loads(request.body or "{}")
    kid_age_band = body.get("kid_age_band")
    if kid_age_band not in {"6-9", "10-13"}:
        return JsonResponse({"error": "kid_age_band must be one of: 6-9, 10-13"}, status=400)

    session_token = _get_session_token(request)
    enabled_topics = body.get("enabled_topics")
    if enabled_topics is not None and not isinstance(enabled_topics, list):
        return JsonResponse({"error": "enabled_topics must be an array of topic slugs"}, status=400)
    custom_category = body.get("custom_category")
    if custom_category is not None and not isinstance(custom_category, str):
        return JsonResponse({"error": "custom_category must be a string"}, status=400)
    source_backed_mode = body.get("source_backed_mode", False)
    if not isinstance(source_backed_mode, bool):
        return JsonResponse({"error": "source_backed_mode must be a boolean"}, status=400)

    try:
        game = create_game(
            session_token=session_token,
            kid_age_band=kid_age_band,
            enabled_topics=enabled_topics,
            custom_topic=custom_category,
            source_backed_mode=source_backed_mode,
        )
    except SystemExit:
        logger.warning("Game creation aborted by worker timeout")
        return JsonResponse({"error": "Question generation timed out. Please try again."}, status=503)
    except ValueError as exc:
        message = str(exc)
        if "Unable to generate a unique question for this turn" in message:
            try:
                game = create_game(
                    session_token=session_token,
                    kid_age_band=kid_age_band,
                    enabled_topics=enabled_topics,
                    custom_topic=custom_category,
                    source_backed_mode=source_backed_mode,
                )
                return JsonResponse(game_to_dict(game), status=201)
            except Exception:
                pass
        return JsonResponse({"error": message}, status=400)
    return JsonResponse(game_to_dict(game), status=201)


@require_GET
def game_state(request: HttpRequest, game_id: str) -> JsonResponse:
    game = get_object_or_404(Game, id=game_id)
    return JsonResponse(game_to_dict(game))


@csrf_exempt
@require_POST
def game_reveal(request: HttpRequest, game_id: str) -> JsonResponse:
    game = get_object_or_404(Game, id=game_id)
    try:
        payload = reveal_answer(game)
    except GameExpiredError as exc:
        return JsonResponse({"error": str(exc), "expired": True, "result": result_to_dict(game)}, status=410)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(payload)


@csrf_exempt
@require_POST
def game_next(request: HttpRequest, game_id: str) -> JsonResponse:
    game = get_object_or_404(Game, id=game_id)
    try:
        advance_turn(game)
    except SystemExit:
        logger.warning("Advance turn aborted by worker timeout for game %s", game_id)
        return JsonResponse({"error": "Question generation timed out. Retrying may succeed."}, status=503)
    except GameExpiredError as exc:
        return JsonResponse({"error": str(exc), "expired": True, "result": result_to_dict(game)}, status=410)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(game_to_dict(game))


@csrf_exempt
@require_POST
def game_prefetch_next(request: HttpRequest, game_id: str) -> JsonResponse:
    game = get_object_or_404(Game, id=game_id)
    try:
        payload = prefetch_next_turn_question(game)
    except GameExpiredError as exc:
        return JsonResponse({"error": str(exc), "expired": True, "result": result_to_dict(game)}, status=410)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(payload, status=200)


@csrf_exempt
@require_POST
def game_end(request: HttpRequest, game_id: str) -> JsonResponse:
    game = get_object_or_404(Game, id=game_id)
    end_game(game)
    return JsonResponse(result_to_dict(game))


@require_GET
def game_result(request: HttpRequest, game_id: str) -> JsonResponse:
    game = get_object_or_404(Game, id=game_id)
    return JsonResponse(result_to_dict(game))


@require_GET
def topics_catalog(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"topics": list_available_topics()})


@csrf_exempt
@require_POST
def game_topics_update(request: HttpRequest, game_id: str) -> JsonResponse:
    body = json.loads(request.body or "{}")
    enabled_topics = body.get("enabled_topics")
    if not isinstance(enabled_topics, list):
        return JsonResponse({"error": "enabled_topics must be an array of topic slugs"}, status=400)

    game = get_object_or_404(Game, id=game_id)
    try:
        update_game_topics(game, enabled_topics)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(game_to_dict(game))


@csrf_exempt
@login_required
@require_POST
def admin_create_episode(request: HttpRequest) -> JsonResponse:
    body = json.loads(request.body or "{}")
    title_hint = body.get("title_hint")
    duration_target_min = int(body.get("duration_target_min", 20))
    task = generate_podcast_episode.delay(title_hint=title_hint, duration_target_min=duration_target_min)
    return JsonResponse({"task_id": task.id}, status=202)


@require_GET
def episode_detail(request: HttpRequest, episode_id: str) -> JsonResponse:
    episode = get_object_or_404(PodcastEpisode, id=episode_id)
    return JsonResponse(episode_to_dict(episode))
