# Generated manually for greenfield bootstrap.

import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Game",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("session_token", models.CharField(db_index=True, max_length=64)),
                ("kid_age_band", models.CharField(choices=[("6-9", "6-9"), ("10-13", "10-13")], max_length=5)),
                ("status", models.CharField(choices=[("active", "active"), ("ended", "ended")], default="active", max_length=16)),
                ("current_turn", models.PositiveIntegerField(default=1)),
                ("active_player", models.CharField(choices=[("kid", "kid"), ("parent", "parent")], default="kid", max_length=16)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("ended_at", models.DateTimeField(blank=True, null=True)),
            ],
        ),
        migrations.CreateModel(
            name="Question",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("audience", models.CharField(choices=[("kid", "kid"), ("parent", "parent")], max_length=16)),
                ("age_band", models.CharField(blank=True, choices=[("6-9", "6-9"), ("10-13", "10-13")], max_length=5, null=True)),
                ("text", models.TextField()),
                ("choices_json", models.JSONField()),
                ("correct_index", models.PositiveIntegerField()),
                ("topic", models.CharField(max_length=120)),
                ("difficulty", models.CharField(default="medium", max_length=32)),
                ("canonical_hash", models.CharField(db_index=True, max_length=64)),
                ("source_model", models.CharField(default="gpt-4.1-mini", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="GameTurnState",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("answered", models.BooleanField(default=False)),
                ("selected_index", models.IntegerField(blank=True, null=True)),
                ("is_correct", models.BooleanField(blank=True, null=True)),
                ("response_ms", models.PositiveIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("current_question", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="quiz.question")),
                ("game", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="turn_state", to="quiz.game")),
            ],
        ),
        migrations.CreateModel(
            name="PlayerState",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(choices=[("kid", "kid"), ("parent", "parent")], max_length=16)),
                ("score", models.PositiveIntegerField(default=0)),
                ("game", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="players", to="quiz.game")),
            ],
            options={"unique_together": {("game", "role")}},
        ),
        migrations.CreateModel(
            name="QuestionBuffer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("audience", models.CharField(choices=[("kid", "kid"), ("parent", "parent")], max_length=16)),
                ("age_band", models.CharField(blank=True, choices=[("6-9", "6-9"), ("10-13", "10-13")], max_length=5, null=True)),
                ("status", models.CharField(choices=[("ready", "ready"), ("reserved", "reserved"), ("used", "used"), ("rejected", "rejected")], db_index=True, default="ready", max_length=16)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("question", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="buffer_entries", to="quiz.question")),
            ],
        ),
        migrations.CreateModel(
            name="GameQuestion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("turn_number", models.PositiveIntegerField()),
                ("used_at", models.DateTimeField(auto_now_add=True)),
                ("answered_correctly", models.BooleanField(default=False)),
                ("response_ms", models.PositiveIntegerField(default=0)),
                ("game", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="game_questions", to="quiz.game")),
                ("question", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="quiz.question")),
            ],
            options={"unique_together": {("game", "turn_number")}},
        ),
    ]
