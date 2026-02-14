from django.db import models

from quiz.models import Question


class ModerationEvent(models.Model):
    RESULT_CHOICES = (("approved", "approved"), ("rejected", "rejected"))

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="moderation_events")
    result = models.CharField(max_length=16, choices=RESULT_CHOICES)
    reason_codes = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
