import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from quiz.models import Game, Question, QuestionBuffer
from quiz.services import ALLOWED_TOPICS, GeneratedQuestion, VerificationResult


class WebEndpointTests(TestCase):
    def test_healthz(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_background_pause_endpoint(self):
        with patch(
            "web.views.pause_and_purge_background_jobs",
            return_value={"paused": True, "purged": 7},
        ):
            response = self.client.post("/ops/background/pause")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["paused"], True)
        self.assertEqual(response.json()["purged"], 7)

    def test_topics_catalog(self):
        response = self.client.get("/topics")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("topics", payload)
        self.assertIn("weird-and-wonderful", payload["topics"])

    def test_home_refresh_clears_question_cache(self):
        q = Question.objects.create(
            audience="kid",
            age_band="6-9",
            text="Temp cache question",
            answer_text="Temp",
            topic="history",
            difficulty="easy",
            canonical_hash="temp-cache-hash",
        )
        QuestionBuffer.objects.create(audience="kid", age_band="6-9", question=q, status="ready")
        self.assertGreater(QuestionBuffer.objects.count(), 0)

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(QuestionBuffer.objects.count(), 0)

    def test_full_game_loop(self):
        create = self.client.post(
            "/games",
            data=json.dumps({"kid_age_band": "6-9"}),
            content_type="application/json",
        )
        self.assertEqual(create.status_code, 201)
        game = create.json()
        gid = game["id"]

        state = self.client.get(f"/games/{gid}")
        self.assertEqual(state.status_code, 200)
        self.assertIn("current_question", state.json())
        self.assertNotIn("turn_number", state.json())
        self.assertIn("time_remaining_sec", state.json())
        first_question = state.json()["current_question"]

        prefetch = self.client.post(f"/games/{gid}/prefetch-next")
        self.assertEqual(prefetch.status_code, 200)

        reveal = self.client.post(f"/games/{gid}/reveal")
        self.assertEqual(reveal.status_code, 200)
        self.assertIn("answer_text", reveal.json())

        nxt = self.client.post(f"/games/{gid}/next")
        self.assertEqual(nxt.status_code, 200)
        second_question = nxt.json()["current_question"]
        self.assertNotEqual(first_question["audience"], second_question["audience"])
        self.assertNotEqual(first_question["text"].strip().lower(), second_question["text"].strip().lower())
        self.assertIn(first_question["topic"], ALLOWED_TOPICS)
        self.assertIn(second_question["topic"], ALLOWED_TOPICS)

        result = self.client.post(f"/games/{gid}/end")
        self.assertEqual(result.status_code, 200)
        self.assertIn("winner", result.json())

        result_get = self.client.get(f"/games/{gid}/result")
        self.assertEqual(result_get.status_code, 200)

    def test_timer_expiry_ends_game(self):
        create = self.client.post(
            "/games",
            data=json.dumps({"kid_age_band": "10-13"}),
            content_type="application/json",
        )
        self.assertEqual(create.status_code, 201)
        gid = create.json()["id"]

        Game.objects.filter(id=gid).update(created_at=timezone.now() - timedelta(minutes=11))

        expired = self.client.post(f"/games/{gid}/reveal")
        self.assertEqual(expired.status_code, 410)
        payload = expired.json()
        self.assertTrue(payload.get("expired"))
        self.assertIn("result", payload)

    def test_game_topic_selection_can_be_updated_live(self):
        create = self.client.post(
            "/games",
            data=json.dumps({"kid_age_band": "6-9"}),
            content_type="application/json",
        )
        self.assertEqual(create.status_code, 201)
        gid = create.json()["id"]

        update = self.client.post(
            f"/games/{gid}/topics",
            data=json.dumps({"enabled_topics": ["weird-and-wonderful", "physics"]}),
            content_type="application/json",
        )
        self.assertEqual(update.status_code, 200)
        payload = update.json()
        self.assertEqual(payload["enabled_topics"], ["weird-and-wonderful", "physics"])
        self.assertIn("weird-and-wonderful", payload["available_topics"])

        invalid = self.client.post(
            f"/games/{gid}/topics",
            data=json.dumps({"enabled_topics": []}),
            content_type="application/json",
        )
        self.assertEqual(invalid.status_code, 400)

        one_topic = self.client.post(
            f"/games/{gid}/topics",
            data=json.dumps({"enabled_topics": ["history"]}),
            content_type="application/json",
        )
        self.assertEqual(one_topic.status_code, 400)

    def test_games_create_rejects_non_boolean_source_mode(self):
        create = self.client.post(
            "/games",
            data=json.dumps({"kid_age_band": "6-9", "source_backed_mode": "yes"}),
            content_type="application/json",
        )
        self.assertEqual(create.status_code, 400)
        self.assertIn("source_backed_mode", create.json()["error"])

    def test_games_create_rejects_single_enabled_topic_without_custom_category(self):
        create = self.client.post(
            "/games",
            data=json.dumps({"kid_age_band": "6-9", "enabled_topics": ["history"]}),
            content_type="application/json",
        )
        self.assertEqual(create.status_code, 400)

    def test_source_backed_mode_reveal_returns_source_metadata(self):
        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            return_value=GeneratedQuestion(
                text="Which planet is called the Red Planet?",
                answer_text="Mars",
                topic="space-astronomy",
                difficulty="easy",
                source_title="NASA Solar System Exploration",
                source_url="https://solarsystem.nasa.gov/planets/mars/overview/",
                source_excerpt="Mars is often called the Red Planet.",
            ),
        ):
            create = self.client.post(
                "/games",
                data=json.dumps({"kid_age_band": "6-9", "source_backed_mode": True}),
                content_type="application/json",
            )
            self.assertEqual(create.status_code, 201)
            gid = create.json()["id"]
            self.assertTrue(create.json()["source_backed_mode"])

            reveal = self.client.post(f"/games/{gid}/reveal")
            self.assertEqual(reveal.status_code, 200)
            payload = reveal.json()
            self.assertEqual(payload["source_title"], "NASA Solar System Exploration")
            self.assertIn("nasa.gov", payload["source_url"])

    def test_source_backed_mode_next_generates_on_demand(self):
        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text="Which planet has the largest volcano in the solar system?",
                    answer_text="Mars",
                    topic="space-astronomy",
                    difficulty="easy",
                    source_title="NASA Solar System Exploration",
                    source_url="https://solarsystem.nasa.gov/planets/mars/in-depth/",
                    source_excerpt="Olympus Mons on Mars is the largest known volcano in the solar system.",
                ),
                GeneratedQuestion(
                    text="Which planet is known for its prominent ring system?",
                    answer_text="Saturn",
                    topic="space-astronomy",
                    difficulty="easy",
                    source_title="NASA Solar System Exploration",
                    source_url="https://solarsystem.nasa.gov/planets/saturn/overview/",
                    source_excerpt="Saturn is famous for its extensive and visible ring system.",
                ),
            ],
        ):
            create = self.client.post(
                "/games",
                data=json.dumps({"kid_age_band": "6-9", "source_backed_mode": True}),
                content_type="application/json",
            )
            self.assertEqual(create.status_code, 201)
            gid = create.json()["id"]

            reveal = self.client.post(f"/games/{gid}/reveal")
            self.assertEqual(reveal.status_code, 200)
            nxt = self.client.post(f"/games/{gid}/next")
            self.assertEqual(nxt.status_code, 200)
            self.assertIn("current_question", nxt.json())

    def test_non_source_mode_next_generates_on_demand(self):
        seq = {"n": 0}
        prompts = [
            ("Name the tallest mountain on Earth.", "Mount Everest"),
            ("Identify the largest planet in our solar system.", "Jupiter"),
            ("State the capital city of Japan.", "Tokyo"),
            ("Give the chemical symbol for gold.", "Au"),
        ]

        def _fake_create_question(audience, age_band=None, **_kwargs):
            seq["n"] += 1
            idx = seq["n"]
            text, answer = prompts[(idx - 1) % len(prompts)]
            return Question.objects.create(
                audience=audience,
                age_band=age_band,
                text=text,
                answer_text=answer,
                topic="space-astronomy",
                difficulty="easy" if audience == "kid" else "medium",
                canonical_hash=f"{audience}-{idx:02d}".ljust(64, "0")[:64],
            )

        with patch("quiz.services.create_question", side_effect=_fake_create_question) as mocked_create:
            create = self.client.post(
                "/games",
                data=json.dumps({"kid_age_band": "6-9", "source_backed_mode": False}),
                content_type="application/json",
            )
            self.assertEqual(create.status_code, 201)
            gid = create.json()["id"]

            reveal = self.client.post(f"/games/{gid}/reveal")
            self.assertEqual(reveal.status_code, 200)
            nxt = self.client.post(f"/games/{gid}/next")
            self.assertEqual(nxt.status_code, 200)
            self.assertIn("current_question", nxt.json())
            self.assertGreaterEqual(mocked_create.call_count, 2)

    def test_custom_category_locks_all_questions_to_that_category(self):
        custom_category = "80s john hughes films"
        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text="Which 1985 John Hughes film stars Anthony Michael Hall as a brainy teen?",
                    answer_text="The Breakfast Club",
                    topic=custom_category,
                    difficulty="easy",
                ),
                GeneratedQuestion(
                    text="In Ferris Bueller's Day Off, what city is Ferris skipping school in?",
                    answer_text="Chicago",
                    topic=custom_category,
                    difficulty="medium",
                ),
            ],
        ):
            create = self.client.post(
                "/games",
                data=json.dumps({"kid_age_band": "6-9", "custom_category": custom_category}),
                content_type="application/json",
            )
            self.assertEqual(create.status_code, 201)
            gid = create.json()["id"]
            self.assertEqual(create.json()["custom_topic"], custom_category)
            first_topic = create.json()["current_question"]["topic"]
            self.assertEqual(first_topic.lower(), custom_category.lower())

            prefetch = self.client.post(f"/games/{gid}/prefetch-next")
            self.assertEqual(prefetch.status_code, 200)
            reveal = self.client.post(f"/games/{gid}/reveal")
            self.assertEqual(reveal.status_code, 200)

            nxt = self.client.post(f"/games/{gid}/next")
            self.assertEqual(nxt.status_code, 200)
            second_topic = nxt.json()["current_question"]["topic"]
            self.assertEqual(second_topic.lower(), custom_category.lower())

            settings_update = self.client.post(
                f"/games/{gid}/topics",
                data=json.dumps({"enabled_topics": ["history"]}),
                content_type="application/json",
            )
            self.assertEqual(settings_update.status_code, 400)

    def test_custom_category_allows_next_turn_despite_topic_word_overlap(self):
        custom_category = "80s john hughes films"
        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text="Which John Hughes film features Ferris Bueller skipping school in Chicago?",
                    answer_text="Ferris Bueller's Day Off",
                    topic=custom_category,
                    difficulty="easy",
                ),
                GeneratedQuestion(
                    text="Which John Hughes film stars Molly Ringwald as Claire in Saturday detention?",
                    answer_text="The Breakfast Club",
                    topic=custom_category,
                    difficulty="medium",
                ),
            ],
        ):
            create = self.client.post(
                "/games",
                data=json.dumps({"kid_age_band": "6-9", "custom_category": custom_category}),
                content_type="application/json",
            )
            self.assertEqual(create.status_code, 201)
            gid = create.json()["id"]

            prefetch = self.client.post(f"/games/{gid}/prefetch-next")
            self.assertEqual(prefetch.status_code, 200)
            reveal = self.client.post(f"/games/{gid}/reveal")
            self.assertEqual(reveal.status_code, 200)

            nxt = self.client.post(f"/games/{gid}/next")
            self.assertEqual(nxt.status_code, 200)
            self.assertEqual(nxt.json()["current_question"]["topic"].lower(), custom_category.lower())
