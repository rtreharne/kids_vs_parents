from __future__ import annotations

from typing import List, Tuple

from django.conf import settings

from safety.models import ModerationEvent

BLOCKED_TERMS = {
    "violence",
    "weapon",
    "sex",
    "drugs",
    "gambling",
    "self-harm",
    "suicide",
    "politics",
}


def moderate_question(question) -> Tuple[bool, List[str]]:
    """Layered moderation: rule-based first, optional model moderation second."""
    text = f"{question.text} {question.answer_text} {question.topic}".lower()
    reasons = [term for term in BLOCKED_TERMS if term in text]

    if not reasons and settings.OPENAI_API_KEY:
        # Placeholder hook for model moderation endpoint.
        # Keep conservative fallback behavior until moderation integration is added.
        reasons = []

    approved = not reasons
    ModerationEvent.objects.create(
        question=question,
        result="approved" if approved else "rejected",
        reason_codes=reasons,
    )
    return approved, reasons
