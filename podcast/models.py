import uuid

from django.db import models


class PodcastEpisode(models.Model):
    STATUS_CHOICES = (
        ("pending", "pending"),
        ("running", "running"),
        ("published", "published"),
        ("failed", "failed"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    title = models.CharField(max_length=255)
    script_text = models.TextField(blank=True)
    audio_path = models.CharField(max_length=512, blank=True)
    duration_sec = models.PositiveIntegerField(default=0)
    published_at = models.DateTimeField(null=True, blank=True)
    rss_guid = models.CharField(max_length=255, unique=True)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PodcastSegment(models.Model):
    SPEAKER_CHOICES = (("kid-host", "kid-host"), ("parent-host", "parent-host"))

    episode = models.ForeignKey(PodcastEpisode, on_delete=models.CASCADE, related_name="segments")
    sequence = models.PositiveIntegerField()
    speaker_role = models.CharField(max_length=16, choices=SPEAKER_CHOICES)
    text = models.TextField()
    audio_path = models.CharField(max_length=512, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("episode", "sequence")
        ordering = ["sequence"]
