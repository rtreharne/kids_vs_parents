# Generated manually for greenfield bootstrap.

import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="PodcastEpisode",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("status", models.CharField(choices=[("pending", "pending"), ("running", "running"), ("published", "published"), ("failed", "failed")], default="pending", max_length=16)),
                ("title", models.CharField(max_length=255)),
                ("script_text", models.TextField(blank=True)),
                ("audio_path", models.CharField(blank=True, max_length=512)),
                ("duration_sec", models.PositiveIntegerField(default=0)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                ("rss_guid", models.CharField(max_length=255, unique=True)),
                ("error_message", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="PodcastSegment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sequence", models.PositiveIntegerField()),
                ("speaker_role", models.CharField(choices=[("kid-host", "kid-host"), ("parent-host", "parent-host")], max_length=16)),
                ("text", models.TextField()),
                ("audio_path", models.CharField(blank=True, max_length=512)),
                ("duration_ms", models.PositiveIntegerField(default=0)),
                ("episode", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="segments", to="podcast.podcastepisode")),
            ],
            options={"ordering": ["sequence"], "unique_together": {("episode", "sequence")}},
        ),
    ]
