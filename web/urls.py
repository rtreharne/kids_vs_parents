from django.urls import path

from web import views

urlpatterns = [
    path("", views.home, name="home"),
    path("healthz", views.healthz, name="healthz"),
    path("ops/background/pause", views.background_pause, name="background-pause"),
    path("topics", views.topics_catalog, name="topics-catalog"),
    path("games", views.games_create, name="games-create"),
    path("games/<uuid:game_id>", views.game_state, name="games-state"),
    path("games/<uuid:game_id>/topics", views.game_topics_update, name="games-topics"),
    path("games/<uuid:game_id>/reveal", views.game_reveal, name="games-reveal"),
    path("games/<uuid:game_id>/prefetch-next", views.game_prefetch_next, name="games-prefetch-next"),
    path("games/<uuid:game_id>/next", views.game_next, name="games-next"),
    path("games/<uuid:game_id>/end", views.game_end, name="games-end"),
    path("games/<uuid:game_id>/result", views.game_result, name="games-result"),
    path("podcast/episodes/<uuid:episode_id>", views.episode_detail, name="podcast-episode-detail"),
]
