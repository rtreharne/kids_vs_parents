from __future__ import annotations

import uuid

from django.db import models


class Game(models.Model):
    AGE_BANDS = (("6-9", "6-9"), ("10-13", "10-13"))
    STATUS_CHOICES = (("active", "active"), ("ended", "ended"))

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_token = models.CharField(max_length=64, db_index=True)
    kid_age_band = models.CharField(max_length=5, choices=AGE_BANDS)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="active")
    enabled_topics = models.JSONField(default=list, blank=True)
    custom_topic = models.CharField(max_length=160, null=True, blank=True)
    source_backed_mode = models.BooleanField(default=False)
    current_turn = models.PositiveIntegerField(default=1)
    active_player = models.CharField(max_length=16, choices=(("kid", "kid"), ("parent", "parent")), default="kid")
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)


class PlayerState(models.Model):
    ROLE_CHOICES = (("kid", "kid"), ("parent", "parent"))

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="players")
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    score = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("game", "role")


class Question(models.Model):
    AUDIENCE_CHOICES = (("kid", "kid"), ("parent", "parent"))

    audience = models.CharField(max_length=16, choices=AUDIENCE_CHOICES)
    age_band = models.CharField(max_length=5, choices=Game.AGE_BANDS, null=True, blank=True)
    text = models.TextField()
    answer_text = models.TextField(default="")
    topic = models.CharField(max_length=120)
    difficulty = models.CharField(max_length=32, default="medium")
    canonical_hash = models.CharField(max_length=64, db_index=True)
    source_model = models.CharField(max_length=64, default="gpt-4.1-mini")
    source_title = models.CharField(max_length=255, blank=True, default="")
    source_url = models.URLField(max_length=500, blank=True, default="")
    source_excerpt = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)


class GameQuestion(models.Model):
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="game_questions")
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    turn_number = models.PositiveIntegerField()
    used_at = models.DateTimeField(auto_now_add=True)
    answered_correctly = models.BooleanField(default=False)
    response_ms = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("game", "turn_number")


class QuestionBuffer(models.Model):
    STATUS_CHOICES = (("ready", "ready"), ("reserved", "reserved"), ("used", "used"), ("rejected", "rejected"))

    audience = models.CharField(max_length=16, choices=Question.AUDIENCE_CHOICES)
    age_band = models.CharField(max_length=5, choices=Game.AGE_BANDS, null=True, blank=True)
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="buffer_entries")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="ready", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)


class GameTurnState(models.Model):
    game = models.OneToOneField(Game, on_delete=models.CASCADE, related_name="turn_state")
    current_question = models.ForeignKey(Question, null=True, blank=True, on_delete=models.SET_NULL)
    answer_revealed = models.BooleanField(default=False)
    answered = models.BooleanField(default=False)
    is_correct = models.BooleanField(null=True, blank=True)
    response_ms = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)
