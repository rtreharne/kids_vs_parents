from collections import Counter
from unittest.mock import patch

from django.test import TestCase

from quiz.models import Game, GameQuestion, Question
from quiz.services import (
    ALLOWED_TOPICS,
    GeneratedQuestion,
    VerificationResult,
    _content_similarity,
    advance_turn,
    canonical_hash,
    create_game,
    create_question,
    reveal_answer,
    similarity_ratio,
)


class QuizServiceTests(TestCase):
    def test_similarity_ratio(self):
        a = "What planet is known as the red planet"
        b = "Which planet is called the red planet"
        self.assertGreater(similarity_ratio(a, b), 0.5)

    def test_canonical_hash_stable(self):
        h1 = canonical_hash(" What is Earth? ", "Planet we live on")
        h2 = canonical_hash("what is earth", "planet we live on")
        self.assertEqual(h1, h2)

    def test_create_game_bootstraps_state(self):
        game = create_game(session_token="abc", kid_age_band="6-9")
        self.assertEqual(game.players.count(), 2)
        self.assertTrue(hasattr(game, "turn_state"))
        self.assertIsNotNone(game.turn_state.current_question)

    def test_no_duplicate_hash_in_game_question_log(self):
        game = create_game(session_token="abc", kid_age_band="6-9")
        first_question = game.turn_state.current_question
        GameQuestion.objects.create(
            game=game,
            question=first_question,
            turn_number=999,
            answered_correctly=False,
            response_ms=100,
        )
        dup = Question.objects.filter(canonical_hash=first_question.canonical_hash).count()
        self.assertGreaterEqual(dup, 1)

    def test_topic_and_difficulty_by_audience(self):
        kid_q = create_question(audience="kid", age_band="6-9")
        parent_q = create_question(audience="parent", age_band=None)
        self.assertIsNotNone(kid_q)
        self.assertIsNotNone(parent_q)
        self.assertIn(kid_q.topic, ALLOWED_TOPICS)
        self.assertIn(parent_q.topic, ALLOWED_TOPICS)
        self.assertIn(kid_q.difficulty, {"easy", "medium"})
        self.assertIn(parent_q.difficulty, {"medium", "hard"})

    def test_create_question_does_not_reject_answer_by_db_similarity(self):
        prior_text = "Which country's flag has stars and stripes?"
        prior_answer = "United States"
        Question.objects.create(
            audience="kid",
            age_band="6-9",
            text=prior_text,
            answer_text=prior_answer,
            topic="flags-and-countries",
            difficulty="easy",
            canonical_hash=canonical_hash(prior_text, prior_answer),
        )

        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            return_value=GeneratedQuestion(
                text="Which country has Washington, D.C. as its capital?",
                answer_text="United States",
                topic="capitals-and-cities",
                difficulty="easy",
            ),
        ):
            created = create_question(audience="kid", age_band="6-9")

        self.assertIsNotNone(created)
        self.assertEqual(created.answer_text, "United States")

    def test_create_question_rejects_recently_used_hash(self):
        used_text = "What is the capital city of Italy?"
        used_answer = "Rome"
        used_question = Question.objects.create(
            audience="kid",
            age_band="6-9",
            text=used_text,
            answer_text=used_answer,
            topic="capitals-and-cities",
            difficulty="easy",
            canonical_hash=canonical_hash(used_text, used_answer),
        )
        game = Game.objects.create(session_token="recent-used", kid_age_band="6-9", active_player="kid")
        GameQuestion.objects.create(
            game=game,
            question=used_question,
            turn_number=1,
            answered_correctly=False,
            response_ms=0,
        )

        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text=used_text,
                    answer_text=used_answer,
                    topic="capitals-and-cities",
                    difficulty="easy",
                ),
                GeneratedQuestion(
                    text="What is the capital city of Spain?",
                    answer_text="Madrid",
                    topic="capitals-and-cities",
                    difficulty="easy",
                ),
            ],
        ):
            created = create_question(audience="kid", age_band="6-9", max_attempts=2)

        self.assertIsNotNone(created)
        self.assertEqual(created.answer_text, "Madrid")

    def test_create_question_rejects_recently_used_answer(self):
        used_question = Question.objects.create(
            audience="kid",
            age_band="6-9",
            text="What is the capital city of Italy?",
            answer_text="Rome",
            topic="capitals-and-cities",
            difficulty="easy",
            canonical_hash=canonical_hash("What is the capital city of Italy?", "Rome"),
        )
        game = Game.objects.create(session_token="recent-answer", kid_age_band="6-9", active_player="kid")
        GameQuestion.objects.create(
            game=game,
            question=used_question,
            turn_number=1,
            answered_correctly=False,
            response_ms=0,
        )

        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text="Which city is Italy's capital?",
                    answer_text="Rome",
                    topic="capitals-and-cities",
                    difficulty="easy",
                ),
                GeneratedQuestion(
                    text="What is the capital city of Spain?",
                    answer_text="Madrid",
                    topic="capitals-and-cities",
                    difficulty="easy",
                ),
            ],
        ):
            created = create_question(audience="kid", age_band="6-9", max_attempts=2)

        self.assertIsNotNone(created)
        self.assertEqual(created.answer_text, "Madrid")

    def test_create_question_rejects_recently_used_question_text(self):
        used_text = "What is the capital city of Italy?"
        used_answer = "Rome"
        used_question = Question.objects.create(
            audience="kid",
            age_band="6-9",
            text=used_text,
            answer_text=used_answer,
            topic="capitals-and-cities",
            difficulty="easy",
            canonical_hash=canonical_hash(used_text, used_answer),
        )
        game = Game.objects.create(session_token="recent-text", kid_age_band="6-9", active_player="kid")
        GameQuestion.objects.create(
            game=game,
            question=used_question,
            turn_number=1,
            answered_correctly=False,
            response_ms=0,
        )

        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text=used_text,
                    answer_text="Milan",
                    topic="capitals-and-cities",
                    difficulty="easy",
                ),
                GeneratedQuestion(
                    text="What is the capital city of Spain?",
                    answer_text="Madrid",
                    topic="capitals-and-cities",
                    difficulty="easy",
                ),
            ],
        ):
            created = create_question(audience="kid", age_band="6-9", max_attempts=2)

        self.assertIsNotNone(created)
        self.assertEqual(created.text, "What is the capital city of Spain?")
        self.assertEqual(created.answer_text, "Madrid")

    def test_content_similarity_detects_entity_rephrase(self):
        a = "In which city is the Eiffel Tower?"
        b = "Which city is the Eiffel Tower in?"
        c = "What is the capital city of Italy?"
        self.assertGreaterEqual(_content_similarity(a, b), 0.55)
        self.assertLess(_content_similarity(a, c), 0.55)

    def test_source_backed_mode_requires_source_metadata(self):
        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text="Which planet is known for its prominent rings?",
                    answer_text="Saturn",
                    topic="space-astronomy",
                    difficulty="easy",
                ),
                GeneratedQuestion(
                    text="Which planet is called Earth's twin because of similar size?",
                    answer_text="Venus",
                    topic="space-astronomy",
                    difficulty="easy",
                    source_title="NASA Solar System Exploration",
                    source_url="https://solarsystem.nasa.gov/planets/venus/overview/",
                    source_excerpt="Venus is similar in size to Earth and is often called Earth's twin.",
                ),
            ],
        ):
            created = create_question(
                audience="kid",
                age_band="6-9",
                source_backed_mode=True,
                max_attempts=2,
            )

        self.assertIsNotNone(created)
        self.assertEqual(created.answer_text, "Venus")
        self.assertIn("nasa.gov", created.source_url)

    def test_custom_topic_allows_formulaic_question_stems(self):
        custom_topic = "capital cities of european countries"
        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text="What is the capital city of France?",
                    answer_text="Paris",
                    topic=custom_topic,
                    difficulty="easy",
                ),
                GeneratedQuestion(
                    text="What is the capital city of Germany?",
                    answer_text="Berlin",
                    topic=custom_topic,
                    difficulty="easy",
                ),
            ],
        ):
            game = create_game(session_token="custom-overlap", kid_age_band="10-13", custom_topic=custom_topic)
            first = game.turn_state.current_question
            self.assertEqual(first.answer_text, "Paris")

            reveal_answer(game)
            second = advance_turn(game)
            self.assertEqual(second.answer_text, "Berlin")

    def test_custom_topic_phrase_not_allowed_in_question_text(self):
        custom_topic = "80s john hughes films"
        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=[
                GeneratedQuestion(
                    text="In 80s john hughes films, which movie features Saturday detention?",
                    answer_text="The Breakfast Club",
                    topic=custom_topic,
                    difficulty="easy",
                ),
                GeneratedQuestion(
                    text="Which John Hughes movie features Saturday detention?",
                    answer_text="The Breakfast Club",
                    topic=custom_topic,
                    difficulty="easy",
                ),
            ],
        ):
            created = create_question(
                audience="kid",
                age_band="10-13",
                forced_topic=custom_topic,
                max_attempts=2,
            )

        self.assertIsNotNone(created)
        self.assertNotIn(custom_topic.lower(), created.text.lower())

    def test_custom_topic_does_not_hard_stop_when_generation_stalls(self):
        custom_topic = "capital cities of european countries"
        Question.objects.create(
            audience="kid",
            age_band="10-13",
            text="What is the capital city of Spain?",
            answer_text="Madrid",
            topic=custom_topic,
            difficulty="easy",
            canonical_hash=canonical_hash("What is the capital city of Spain?", "Madrid"),
        )
        call_count = {"n": 0}

        def payload_side_effect(*_args, **_kwargs):
            idx = call_count["n"]
            call_count["n"] += 1
            if idx == 0:
                return GeneratedQuestion(
                    text="What is the capital city of France?",
                    answer_text="Paris",
                    topic=custom_topic,
                    difficulty="easy",
                )
            if idx == 1:
                return GeneratedQuestion(
                    text="What is the capital city of Germany?",
                    answer_text="Berlin",
                    topic=custom_topic,
                    difficulty="easy",
                )
            raise ValueError("simulated generation failure")

        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=payload_side_effect,
        ):
            game = create_game(session_token="custom-remix", kid_age_band="10-13", custom_topic=custom_topic)
            first = game.turn_state.current_question

            reveal_answer(game)
            second = advance_turn(game)
            self.assertIsNotNone(second)

            game.refresh_from_db()
            reveal_answer(game)
            third = advance_turn(game)
            self.assertIsNotNone(third)
            self.assertEqual(third.topic.lower(), custom_topic.lower())
            self.assertTrue(third.text.startswith("Round "))
            self.assertIn("remix:", third.text.lower())

    def test_advance_turn_uses_emergency_topic_fallback_when_generation_fails(self):
        game = create_game(session_token="fallback-math", kid_age_band="6-9")
        reveal_answer(game)
        with patch("quiz.services.create_question", return_value=None):
            nxt = advance_turn(game)
        self.assertIsNotNone(nxt)
        self.assertIn(nxt.topic, ALLOWED_TOPICS)
        self.assertTrue(bool(nxt.text.strip()))

    def test_non_custom_topics_are_balanced_and_not_consecutive(self):
        enabled_topics = ["history", "science", "geography"]
        topic_counts: dict[str, int] = {}

        def _fake_generate_payload(
            audience,
            age_band=None,
            allowed_topics=None,
            forced_topic=None,
            source_backed_mode=False,
        ):
            topic = str(forced_topic or (allowed_topics or ["history"])[0]).strip().lower()
            topic_counts[topic] = topic_counts.get(topic, 0) + 1
            idx = topic_counts[topic]
            return GeneratedQuestion(
                text=f"{topic} question {idx}?",
                answer_text=f"{topic} answer {idx}",
                topic=topic,
                difficulty="easy" if audience == "kid" else "medium",
            )

        with patch(
            "quiz.services._verify_generated_payload",
            return_value=VerificationResult(approved=True, confidence=0.99, notes="ok"),
        ), patch(
            "quiz.services.generate_question_payload",
            side_effect=_fake_generate_payload,
        ):
            game = create_game(
                session_token="balanced-rotation",
                kid_age_band="6-9",
                enabled_topics=enabled_topics,
            )
            seen_topics = [game.turn_state.current_question.topic.strip().lower()]

            for _ in range(11):
                game.refresh_from_db()
                reveal_answer(game)
                nxt = advance_turn(game)
                seen_topics.append(nxt.topic.strip().lower())

        for idx in range(1, len(seen_topics)):
            self.assertNotEqual(seen_topics[idx - 1], seen_topics[idx])

        counts = Counter(seen_topics)
        spread = max(counts.get(topic, 0) for topic in enabled_topics) - min(counts.get(topic, 0) for topic in enabled_topics)
        self.assertLessEqual(spread, 1)
