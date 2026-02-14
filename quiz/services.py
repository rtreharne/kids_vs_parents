from __future__ import annotations

import hashlib
import json
import logging
import random
import re
from datetime import timedelta
from dataclasses import dataclass
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from jobs.control import background_jobs_paused
from quiz.models import Game, GameQuestion, GameTurnState, PlayerState, Question, QuestionBuffer
from safety.services import moderate_question

logger = logging.getLogger(__name__)

ALLOWED_TOPICS = [
    "geography",
    "history",
    "science",
    "weird-and-wonderful",
    "chemistry",
    "physics",
    "biology",
    "world-landmarks",
    "flags-and-countries",
    "capitals-and-cities",
    "space-astronomy",
    "animals-habitats",
    "earth-weather-climate",
    "human-body-basics",
    "math-mental-arithmetic",
]

TOPIC_KEYWORDS = {
    "geography": {"country", "city", "continent", "ocean", "river", "mountain", "state", "map"},
    "history": {"year", "war", "empire", "king", "queen", "century", "revolution", "ancient"},
    "science": {"atom", "molecule", "energy", "force", "cell", "element", "chemical", "physics"},
    "weird-and-wonderful": {"strange", "weird", "rare", "odd", "unexpected", "record", "unusual", "fact"},
    "chemistry": {"atom", "molecule", "element", "compound", "acid", "base", "chemical", "reaction"},
    "physics": {"force", "mass", "energy", "speed", "gravity", "motion", "newton", "electricity"},
    "biology": {"cell", "organism", "species", "dna", "ecosystem", "photosynthesis", "animal", "plant"},
    "world-landmarks": {"tower", "statue", "pyramid", "temple", "bridge", "monument", "palace"},
    "flags-and-countries": {"flag", "country", "nation", "stripe", "star", "symbol", "capital"},
    "capitals-and-cities": {"capital", "city", "state", "country", "metro", "population"},
    "space-astronomy": {"planet", "star", "galaxy", "orbit", "moon", "solar", "astronomy"},
    "animals-habitats": {"animal", "habitat", "forest", "desert", "ocean", "species", "mammal"},
    "earth-weather-climate": {"weather", "climate", "rain", "storm", "temperature", "wind", "earth"},
    "human-body-basics": {"heart", "lung", "bone", "muscle", "brain", "blood", "body"},
    "math-mental-arithmetic": {"plus", "minus", "times", "divide", "sum", "product", "equation"},
}

TOPIC_FALLBACK_BANK = {
    "geography": {
        "kid": [
            ("What is the capital city of France?", "Paris", "easy"),
            ("Which continent is Egypt in?", "Africa", "easy"),
            ("Which ocean is the largest on Earth?", "Pacific Ocean", "easy"),
        ],
        "parent": [
            ("Which river flows through Budapest?", "Danube", "medium"),
            ("What is the capital of New Zealand?", "Wellington", "medium"),
            ("Which strait separates Asia from North America?", "Bering Strait", "hard"),
        ],
    },
    "history": {
        "kid": [
            ("Who was the first President of the United States?", "George Washington", "easy"),
            ("In which year did World War II end?", "1945", "medium"),
            ("Which wall fell in 1989 in Germany?", "Berlin Wall", "medium"),
        ],
        "parent": [
            ("In what year did the Roman Empire split into Eastern and Western halves?", "395", "hard"),
            ("Who was the British prime minister at the start of World War II in 1939?", "Neville Chamberlain", "hard"),
            ("What treaty ended World War I in 1919?", "Treaty of Versailles", "medium"),
        ],
    },
    "science": {
        "kid": [
            ("What gas do plants absorb from the air?", "Carbon dioxide", "easy"),
            ("How many planets are in our solar system?", "8", "easy"),
            ("What is H2O commonly called?", "Water", "easy"),
        ],
        "parent": [
            ("What is the SI unit of electric current?", "Ampere", "medium"),
            ("What particle has a negative electric charge?", "Electron", "medium"),
            ("What is the chemical symbol for sodium?", "Na", "hard"),
        ],
    },
    "weird-and-wonderful": {
        "kid": [
            ("What animal has three hearts?", "Octopus", "easy"),
            ("Which planet has a day longer than its year?", "Venus", "medium"),
            ("What metal is liquid at room temperature?", "Mercury", "easy"),
            ("What color is horseshoe crab blood?", "Blue", "medium"),
            ("Which common yellow fruit is botanically a berry?", "Banana", "medium"),
            ("What food can stay edible for thousands of years?", "Honey", "medium"),
            ("Which mammal can truly fly?", "Bat", "easy"),
            ("What gas makes your voice sound squeaky?", "Helium", "easy"),
        ],
        "parent": [
            ("Which country is located in all four hemispheres?", "Kiribati", "hard"),
            ("Which mammal has venomous ankle spurs?", "Platypus", "hard"),
            ("Which jellyfish can revert to a juvenile stage?", "Turritopsis dohrnii", "hard"),
            ("What is the largest living structure on Earth?", "Great Barrier Reef", "medium"),
            ("Which moon has seas of liquid methane?", "Titan", "hard"),
            ("What is the largest known organism by mass?", "Armillaria ostoyae", "hard"),
            ("What color is the blood of Antarctic icefish?", "Colorless", "hard"),
            ("What is the scientific name of the axolotl?", "Ambystoma mexicanum", "hard"),
        ],
    },
    "chemistry": {
        "kid": [
            ("What is the chemical symbol for oxygen?", "O", "easy"),
            ("What gas do humans breathe in to stay alive?", "Oxygen", "easy"),
            ("What is the pH of pure water at room temperature?", "7", "medium"),
            ("What is the common name for NaCl?", "Salt", "easy"),
            ("What do we call a change where a new substance forms?", "Chemical reaction", "medium"),
        ],
        "parent": [
            ("What is the chemical symbol for potassium?", "K", "medium"),
            ("What is the molar mass of water in g/mol?", "18", "hard"),
            ("What particle determines an element's atomic number?", "Proton", "medium"),
            ("What is the pH range of acids?", "Below 7", "medium"),
            ("What type of bond involves sharing electron pairs?", "Covalent bond", "hard"),
        ],
    },
    "physics": {
        "kid": [
            ("What force pulls objects toward Earth?", "Gravity", "easy"),
            ("What is measured in degrees Celsius?", "Temperature", "easy"),
            ("What do we call a push or a pull?", "Force", "easy"),
            ("What color has the longest wavelength in visible light?", "Red", "medium"),
            ("What unit is used to measure electric current?", "Ampere", "medium"),
        ],
        "parent": [
            ("What is the SI unit of force?", "Newton", "medium"),
            ("What law states force equals mass times acceleration?", "Newton's second law", "hard"),
            ("What is the speed of light in vacuum in km/s?", "300000", "hard"),
            ("What quantity is conserved in a closed system?", "Energy", "medium"),
            ("What is the unit of electrical resistance?", "Ohm", "medium"),
        ],
    },
    "biology": {
        "kid": [
            ("What part of the plant usually grows underground?", "Root", "easy"),
            ("What gas do plants release during photosynthesis?", "Oxygen", "easy"),
            ("What is the largest organ in the human body?", "Skin", "easy"),
            ("What do we call animals that eat only plants?", "Herbivores", "medium"),
            ("How many chambers are in a human heart?", "4", "medium"),
        ],
        "parent": [
            ("What molecule carries genetic information in cells?", "DNA", "medium"),
            ("What organelle is known as the cell's powerhouse?", "Mitochondrion", "medium"),
            ("What is the process of cell division for growth called?", "Mitosis", "hard"),
            ("What blood type is known as the universal donor?", "O negative", "hard"),
            ("What is the scientific name for humans?", "Homo sapiens", "medium"),
        ],
    },
    "world-landmarks": {
        "kid": [
            ("In which country is the Great Pyramid of Giza?", "Egypt", "easy"),
            ("In which country is the Taj Mahal?", "India", "easy"),
            ("In which city is the Colosseum?", "Rome", "easy"),
            ("In which city is the Sydney Opera House?", "Sydney", "easy"),
            ("In which city is Burj Khalifa?", "Dubai", "easy"),
            ("In which city is Big Ben?", "London", "easy"),
            ("In which city is the Leaning Tower of Pisa?", "Pisa", "easy"),
            ("In which city is the Statue of Liberty?", "New York City", "easy"),
            ("In which country is Petra?", "Jordan", "easy"),
            ("In which country is Chichen Itza?", "Mexico", "easy"),
        ],
        "parent": [
            ("In which city is the Christ the Redeemer statue?", "Rio de Janeiro", "medium"),
            ("What city is home to the Sagrada Familia basilica?", "Barcelona", "medium"),
            ("Machu Picchu is located in which country?", "Peru", "hard"),
            ("Angkor Wat is located in which country?", "Cambodia", "medium"),
            ("The Alhambra is in which Spanish city?", "Granada", "hard"),
            ("The Blue Mosque is in which city?", "Istanbul", "medium"),
            ("The Acropolis overlooks which city?", "Athens", "medium"),
            ("Mont-Saint-Michel is located in which country?", "France", "hard"),
            ("The Potala Palace is in which city?", "Lhasa", "hard"),
            ("The Moai statues on Easter Island are part of which country?", "Chile", "hard"),
        ],
    },
    "flags-and-countries": {
        "kid": [
            ("Which country's flag is known as the Union Jack?", "United Kingdom", "easy"),
            ("Which country's flag has a red circle on white background?", "Japan", "easy"),
            ("Which country's flag has stars and stripes?", "United States", "easy"),
            ("Which country's flag has green, white, and orange vertical stripes?", "Ireland", "easy"),
            ("Which country's flag has blue and yellow horizontal stripes?", "Ukraine", "easy"),
            ("Which country's flag has a yellow star on a red background?", "Vietnam", "easy"),
            ("Which country's flag has a yellow diamond with a blue globe?", "Brazil", "easy"),
            ("Which country's flag has black, red, and yellow horizontal stripes?", "Germany", "easy"),
            ("Which country's flag has a white star and crescent on red?", "Turkey", "easy"),
        ],
        "parent": [
            ("What country has a cedar tree on its flag?", "Lebanon", "medium"),
            ("Which country's flag has a yellow cross on a blue field?", "Sweden", "medium"),
            ("What country has a dragon on its national flag?", "Bhutan", "hard"),
            ("Which country has the only non-rectangular national flag?", "Nepal", "hard"),
            ("Which country's flag has a black double-headed eagle on red?", "Albania", "hard"),
            ("Which country's flag has a white cross on a red field?", "Switzerland", "medium"),
            ("Which country's flag shows a sun with 24 rays?", "North Macedonia", "hard"),
            ("Which country's flag has five stars on a red field?", "China", "medium"),
            ("Which country's flag has a red-white-red horizontal tricolor?", "Austria", "medium"),
            ("Which country's flag has blue and white stripes with a Star of David?", "Israel", "medium"),
        ],
    },
    "capitals-and-cities": {
        "kid": [
            ("What is the capital city of Italy?", "Rome", "easy"),
            ("What is the capital city of Japan?", "Tokyo", "easy"),
            ("What is the capital city of Australia?", "Canberra", "medium"),
        ],
        "parent": [
            ("What is the capital of Kazakhstan?", "Astana", "medium"),
            ("What is the capital city of Morocco?", "Rabat", "medium"),
            ("What is the capital of Sri Lanka?", "Sri Jayawardenepura Kotte", "hard"),
        ],
    },
    "space-astronomy": {
        "kid": [
            ("Which planet is known as the Red Planet?", "Mars", "easy"),
            ("What is the name of Earth's natural satellite?", "Moon", "easy"),
            ("Which star is at the center of our solar system?", "Sun", "easy"),
        ],
        "parent": [
            ("What galaxy contains our solar system?", "Milky Way", "medium"),
            ("What is the term for a star explosion?", "Supernova", "medium"),
            ("Which planet has the shortest year in the solar system?", "Mercury", "hard"),
        ],
    },
    "animals-habitats": {
        "kid": [
            ("Which animal is known as the king of the jungle?", "Lion", "easy"),
            ("Which mammal can fly naturally?", "Bat", "easy"),
            ("Polar bears primarily live in which region?", "Arctic", "easy"),
        ],
        "parent": [
            ("What is the largest species of shark?", "Whale shark", "medium"),
            ("Which biome is home to kangaroos in the wild?", "Australian grasslands", "hard"),
            ("What is the fastest land animal?", "Cheetah", "medium"),
        ],
    },
    "earth-weather-climate": {
        "kid": [
            ("What do we call frozen rain that falls as ice pellets?", "Hail", "easy"),
            ("Which layer protects Earth from ultraviolet radiation?", "Ozone layer", "medium"),
            ("What scale is commonly used to measure temperature in the U.S.?", "Fahrenheit", "easy"),
        ],
        "parent": [
            ("What instrument measures atmospheric pressure?", "Barometer", "medium"),
            ("What is the boundary between weather systems called?", "Front", "hard"),
            ("What is the long-term average of weather in an area called?", "Climate", "medium"),
        ],
    },
    "human-body-basics": {
        "kid": [
            ("Which organ pumps blood through your body?", "Heart", "easy"),
            ("How many lungs does a human normally have?", "2", "easy"),
            ("Which bone protects the brain?", "Skull", "easy"),
        ],
        "parent": [
            ("What blood cells carry oxygen?", "Red blood cells", "medium"),
            ("What is the largest organ in the human body?", "Skin", "medium"),
            ("Which part of the brain controls balance?", "Cerebellum", "hard"),
        ],
    },
    "math-mental-arithmetic": {
        "kid": [
            ("What is 9 plus 7?", "16", "easy"),
            ("What is 8 times 6?", "48", "easy"),
            ("What is 100 minus 45?", "55", "easy"),
        ],
        "parent": [
            ("What is 15 percent of 200?", "30", "medium"),
            ("What is 27 multiplied by 14?", "378", "medium"),
            ("What is the square root of 324?", "18", "hard"),
        ],
    },
}

PARENTING_TERMS = {"parenting", "parent", "parents", "mother", "father", "mom", "dad"}
CONTENT_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "by",
    "call",
    "called",
    "city",
    "country",
    "do",
    "does",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "its",
    "known",
    "of",
    "on",
    "or",
    "the",
    "to",
    "was",
    "what",
    "which",
    "who",
}
RECENT_DIVERSITY_WINDOW = 120
RECENT_ANSWER_WINDOW = 50
CONTENT_SIMILARITY_THRESHOLD = 0.62
QUESTION_SIMILARITY_THRESHOLD = 0.84
GENERATION_TIMEOUT_SECONDS = 5
VERIFIER_TIMEOUT_SECONDS = 5
PROMPT_RECENT_QUESTION_LIMIT = 5
PROMPT_RECENT_ANSWER_LIMIT = 1000
RECENT_USED_QUESTION_WINDOW = 1000
RECENT_USED_ANSWER_WINDOW = 1000


class GameExpiredError(ValueError):
    pass


@dataclass
class GeneratedQuestion:
    text: str
    answer_text: str
    topic: str
    difficulty: str
    source_title: str = ""
    source_url: str = ""
    source_excerpt: str = ""


@dataclass
class VerificationResult:
    approved: bool
    confidence: float
    notes: str = ""


def list_available_topics() -> list[str]:
    return list(ALLOWED_TOPICS)


def sanitize_topics(topics: list[str] | None) -> list[str]:
    if not topics:
        return []
    normalized = {str(topic).strip().lower() for topic in topics}
    return [topic for topic in ALLOWED_TOPICS if topic in normalized]


def enabled_topics_for_game(game: Game) -> list[str]:
    configured = sanitize_topics(game.enabled_topics if isinstance(game.enabled_topics, list) else None)
    return configured or list(ALLOWED_TOPICS)


def sanitize_custom_topic(custom_topic: str | None) -> str | None:
    if custom_topic is None:
        return None
    normalized = re.sub(r"\s+", " ", str(custom_topic)).strip()
    if len(normalized) < 3:
        return None
    return normalized[:160]


def _normalize_difficulty(audience: str, raw_difficulty: str) -> str:
    normalized = (raw_difficulty or "").strip().lower()
    if audience == "kid":
        if normalized in {"easy", "medium"}:
            return normalized
        return "easy"
    if normalized in {"medium", "hard"}:
        return normalized
    return "hard"


def canonicalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", "", text.lower())).strip()


def _contains_custom_topic_phrase(question_text: str, custom_topic: str | None) -> bool:
    normalized_topic = canonicalize(custom_topic or "")
    if len(normalized_topic) < 3:
        return False
    normalized_question = canonicalize(question_text or "")
    return f" {normalized_topic} " in f" {normalized_question} "


def canonical_hash(text: str, answer_text: str) -> str:
    payload = canonicalize(text) + "|" + canonicalize(answer_text)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def similarity_ratio(a: str, b: str) -> float:
    a_tokens = set(canonicalize(a).split())
    b_tokens = set(canonicalize(b).split())
    if not a_tokens or not b_tokens:
        return 0.0
    overlap = len(a_tokens.intersection(b_tokens))
    return (2 * overlap) / (len(a_tokens) + len(b_tokens))


def _content_tokens(text: str) -> set[str]:
    return {
        token
        for token in canonicalize(text).split()
        if token not in CONTENT_STOPWORDS and (len(token) > 2 or token.isdigit())
    }


def _content_similarity(a: str, b: str) -> float:
    a_tokens = _content_tokens(a)
    b_tokens = _content_tokens(b)
    if not a_tokens or not b_tokens:
        return 0.0
    overlap = len(a_tokens.intersection(b_tokens))
    return (2 * overlap) / (len(a_tokens) + len(b_tokens))


def _recent_topics(limit: int = 6) -> list[str]:
    return [
        topic.strip().lower()
        for topic in Question.objects.order_by("-created_at").values_list("topic", flat=True)[:limit]
        if topic
    ]


def _random_topic(allowed_topics: list[str] | None = None) -> str:
    topic_pool = sanitize_topics(allowed_topics) or list(ALLOWED_TOPICS)
    recent = set(_recent_topics())
    candidates = [topic for topic in topic_pool if topic not in recent]
    if not candidates:
        candidates = topic_pool
    return random.choice(candidates)


def _is_topic_allowed(topic: str) -> bool:
    return topic.strip().lower() in ALLOWED_TOPICS


def _is_topic_content(text: str, topic: str) -> bool:
    tokens = set(canonicalize(text).split())
    topic_tokens = set(canonicalize(topic).split())
    keywords = TOPIC_KEYWORDS.get(topic, set())
    return bool(tokens.intersection(topic_tokens.union(keywords)))


def _contains_parenting_terms(text: str) -> bool:
    tokens = set(canonicalize(text).split())
    return bool(tokens.intersection(PARENTING_TERMS))


def _is_valid_source_url(source_url: str) -> bool:
    candidate = (source_url or "").strip()
    if not candidate:
        return False
    try:
        parsed = urlparse(candidate)
    except Exception:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _is_valid_payload(payload: GeneratedQuestion, require_source: bool = False) -> bool:
    if not payload.text.strip() or not payload.answer_text.strip():
        return False
    if not payload.topic.strip():
        return False
    merged = f"{payload.text} {payload.answer_text}"
    if _contains_parenting_terms(merged):
        return False
    # Require concise, unequivocal-style answer.
    if len(payload.answer_text.split()) > 8:
        return False
    if require_source:
        if len((payload.source_title or "").strip()) < 3:
            return False
        if not _is_valid_source_url(payload.source_url):
            return False
    return True


def _is_valid_question_instance(question: Question, require_source: bool = False) -> bool:
    payload = GeneratedQuestion(
        text=question.text,
        answer_text=question.answer_text,
        topic=question.topic,
        difficulty=question.difficulty,
        source_title=question.source_title,
        source_url=question.source_url,
        source_excerpt=question.source_excerpt,
    )
    return _is_valid_payload(payload, require_source=require_source)


def _recent_question_texts(audience: str, age_band: str | None, limit: int = 40) -> list[str]:
    # Pull from both audiences to reduce cross-pool repetition.
    qs = Question.objects.all()
    return list(qs.order_by("-created_at").values_list("text", flat=True)[:limit])


def _recent_answer_texts(limit: int = 40) -> list[str]:
    return [
        answer
        for answer in Question.objects.order_by("-created_at").values_list("answer_text", flat=True)[:limit]
        if answer and answer.strip()
    ]


def _recently_used_answer_texts(limit: int = RECENT_USED_ANSWER_WINDOW) -> list[str]:
    safe_limit = max(0, int(limit))
    answers = GameQuestion.objects.order_by("-used_at").values_list("question__answer_text", flat=True)[:safe_limit]
    seen: set[str] = set()
    result: list[str] = []
    for answer in answers:
        candidate = (answer or "").strip()
        normalized = canonicalize(candidate)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(candidate)
    return result


def _recently_used_answer_canonicals(limit: int = RECENT_USED_ANSWER_WINDOW) -> set[str]:
    return {canonicalize(answer) for answer in _recently_used_answer_texts(limit=limit)}


def _recent_questions(limit: int = RECENT_DIVERSITY_WINDOW) -> list[tuple[str, str, str]]:
    return list(
        Question.objects.order_by("-created_at").values_list("text", "answer_text", "topic")[:limit]
    )


def _recently_used_question_hashes(limit: int = RECENT_USED_QUESTION_WINDOW) -> set[str]:
    safe_limit = max(0, int(limit))
    return {
        c_hash
        for c_hash in GameQuestion.objects.order_by("-used_at").values_list("question__canonical_hash", flat=True)[:safe_limit]
        if c_hash
    }


def _recently_used_question_text_canonicals(limit: int = RECENT_USED_QUESTION_WINDOW) -> set[str]:
    safe_limit = max(0, int(limit))
    return {
        canonicalize(text)
        for text in GameQuestion.objects.order_by("-used_at").values_list("question__text", flat=True)[:safe_limit]
        if text and canonicalize(text)
    }


def _reuses_recent_answer(answer_text: str, recent_questions: list[tuple[str, str, str]]) -> bool:
    normalized = canonicalize(answer_text)
    if not normalized:
        return False
    recent_answers = {
        canonicalize(answer)
        for _, answer, _ in recent_questions[:RECENT_ANSWER_WINDOW]
        if answer
    }
    return normalized in recent_answers


def _too_similar_to_recent_pool(text: str, topic: str, recent_questions: list[tuple[str, str, str]]) -> bool:
    normalized_topic = topic.strip().lower()
    for prior_text, _, prior_topic in recent_questions:
        if similarity_ratio(text, prior_text) >= QUESTION_SIMILARITY_THRESHOLD:
            return True
        if prior_topic and prior_topic.strip().lower() == normalized_topic:
            if _content_similarity(text, prior_text) >= CONTENT_SIMILARITY_THRESHOLD:
                return True
    return False


def _build_generation_prompt(
    audience: str,
    age_band: str | None,
    topic: str,
    source_backed_mode: bool = False,
) -> str:
    if audience == "kid":
        difficulty_brief = (
            "Target children aged 6-9 or 10-13. Use simple wording and age-appropriate school-level facts. "
            "The answer must be short and unambiguous (a single word, number, date, place, or name)."
        )
    else:
        difficulty_brief = (
            "Target adults. Use higher difficulty than kid questions with precise, verifiable general knowledge facts. "
            "The answer must still be unambiguous and concise."
        )

    recent = _recent_question_texts(audience=audience, age_band=age_band, limit=PROMPT_RECENT_QUESTION_LIMIT)
    recent_answers = _recently_used_answer_texts(limit=PROMPT_RECENT_ANSWER_LIMIT)
    logger.info(
        "Question generation context audience=%s topic=%s blocked_answers_count=%d blocked_answers_limit=%d",
        audience,
        topic,
        len(recent_answers),
        PROMPT_RECENT_ANSWER_LIMIT,
    )
    avoid_lines = "\n".join(f"- {text}" for text in recent[:PROMPT_RECENT_QUESTION_LIMIT]) or "- (none)"
    avoid_answer_lines = "\n".join(f"- {answer}" for answer in recent_answers[:PROMPT_RECENT_ANSWER_LIMIT]) or "- (none)"
    topic_specific_constraints = ""
    if topic == "weird-and-wonderful":
        topic_specific_constraints = (
            "- For topic 'weird-and-wonderful', use genuinely weird or unexpected real facts.\n"
            "- Facts must be verifiable and mainstream-accepted; no paranormal claims, hoaxes, or myths.\n"
        )
    elif not _is_topic_allowed(topic):
        topic_specific_constraints = (
            f"- This is a custom category: '{topic}'. Stay strictly inside this category.\n"
            "- Keep each question factual and verifiable with one exact answer.\n"
            "- Do not include the category phrase verbatim in the question text.\n"
        )
    source_constraints = ""
    return_keys = "text, answer_text, topic, difficulty"
    if source_backed_mode:
        source_constraints = (
            "- Include one reputable source that directly supports the answer.\n"
            "- source_url must be a full http/https URL to the specific page used.\n"
            "- source_title must be the source/page title.\n"
            "- source_excerpt must be a short paraphrase of the supporting fact (max 25 words, no quotes).\n"
        )
        return_keys = "text, answer_text, topic, difficulty, source_title, source_url, source_excerpt"
    return (
        f"Generate one safe spoken quiz question on topic '{topic}' for audience='{audience}' age_band='{age_band or 'adult'}'.\n"
        f"{difficulty_brief}\n"
        "Constraints:\n"
        f"- Topic must be exactly '{topic}'.\n"
        f"{topic_specific_constraints}"
        "- Must have one unequivocal factual answer.\n"
        "- Must be clearly different from questions used for the other audience.\n"
        "- Do not ask opinion, open-ended, or subjective questions.\n"
        "- Do not produce questions about parenting.\n"
        "- Do not repeat or closely paraphrase previous questions.\n"
        "- Hard rule: never output previously used question wording with a different answer.\n"
        "- Prefer less common examples; avoid overused defaults like Eiffel Tower or Canadian flag when alternatives exist.\n"
        "- Hard rule: your answer must not match any blocked answer (case- and punctuation-insensitive).\n"
        "- If an answer would match a blocked answer, regenerate internally until unique.\n"
        f"{source_constraints}"
        f"- Return strict JSON with keys: {return_keys}.\n"
        "- Keep text <= 22 words.\n"
        "Avoid similar wording to these prior questions:\n"
        f"{avoid_lines}\n"
        "Blocked answers from the last 1000 played questions:\n"
        f"{avoid_answer_lines}"
    )


def _verify_generated_payload(
    payload: GeneratedQuestion,
    audience: str,
    age_band: str | None,
    source_backed_mode: bool = False,
) -> VerificationResult:
    if not _is_valid_payload(payload, require_source=source_backed_mode):
        return VerificationResult(approved=False, confidence=0.0, notes="invalid_payload")

    if not source_backed_mode:
        # Fast path for live gameplay: rely on structural checks + moderation.
        return VerificationResult(approved=True, confidence=0.62, notes="fast_heuristic")

    if not settings.OPENAI_API_KEY:
        # In offline mode, trust structural checks only.
        return VerificationResult(approved=True, confidence=0.55, notes="heuristic_only")

    try:
        from openai import OpenAI

        client = OpenAI(api_key=settings.OPENAI_API_KEY)
        verification_prompt = (
            "Evaluate this quiz QA pair for factual correctness and answer exactness.\n"
            f"audience={audience}\n"
            f"age_band={age_band or 'adult'}\n"
            f"question={payload.text}\n"
            f"answer={payload.answer_text}\n"
            f"topic={payload.topic}\n"
            f"source_title={payload.source_title or '(none)'}\n"
            f"source_url={payload.source_url or '(none)'}\n"
            f"source_excerpt={payload.source_excerpt or '(none)'}\n"
            "Return strict JSON with keys: approved, confidence, notes.\n"
            "approved must be true only when the answer is very likely correct and specific.\n"
            "confidence must be a number from 0 to 1."
        )
        response = client.chat.completions.create(
            model="gpt-4.1-mini",
            temperature=0.0,
            response_format={"type": "json_object"},
            timeout=VERIFIER_TIMEOUT_SECONDS,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict factual verifier. "
                        "Reject uncertain or weakly sourced claims."
                    ),
                },
                {"role": "user", "content": verification_prompt},
            ],
        )
        verdict_payload = json.loads(response.choices[0].message.content)
        approved = bool(verdict_payload.get("approved"))
        confidence = float(verdict_payload.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, confidence))
        minimum_confidence = 0.72 if source_backed_mode else 0.68
        if confidence < minimum_confidence:
            approved = False
        return VerificationResult(
            approved=approved,
            confidence=confidence,
            notes=str(verdict_payload.get("notes", ""))[:240],
        )
    except SystemExit as exc:  # pragma: no cover
        logger.warning("Verifier pass aborted by worker signal: %s", exc)
        return VerificationResult(approved=False, confidence=0.0, notes="verifier_aborted")
    except Exception as exc:  # pragma: no cover
        logger.warning("Verifier pass failed: %s", exc)
        return VerificationResult(approved=False, confidence=0.0, notes="verifier_error")


def generate_question_payload(
    audience: str,
    age_band: str | None = None,
    allowed_topics: list[str] | None = None,
    forced_topic: str | None = None,
    source_backed_mode: bool = False,
) -> GeneratedQuestion:
    topic = sanitize_custom_topic(forced_topic) or _random_topic(allowed_topics=allowed_topics)
    prompt = _build_generation_prompt(
        audience=audience,
        age_band=age_band,
        topic=topic,
        source_backed_mode=source_backed_mode,
    )

    if settings.OPENAI_API_KEY:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=settings.OPENAI_API_KEY)
            logger.info(
                "Calling OpenAI question generation audience=%s topic=%s prompt_has_blocked_answers_section=%s blocked_answers_limit=%d",
                audience,
                topic,
                "Blocked answers from the last 1000 played questions:" in prompt,
                PROMPT_RECENT_ANSWER_LIMIT,
            )
            response = client.chat.completions.create(
                model="gpt-4.1-mini",
                temperature=0.0,
                response_format={"type": "json_object"},
                timeout=GENERATION_TIMEOUT_SECONDS,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You produce only family-friendly factual quiz questions. "
                            "Every question must have exactly one clear, verifiable answer."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
            )
            payload = json.loads(response.choices[0].message.content)
            return GeneratedQuestion(
                text=payload["text"],
                answer_text=payload["answer_text"],
                topic=topic,
                difficulty=payload.get("difficulty", "medium"),
                source_title=str(payload.get("source_title", "")).strip(),
                source_url=str(payload.get("source_url", "")).strip(),
                source_excerpt=str(payload.get("source_excerpt", "")).strip(),
            )
        except SystemExit as exc:  # pragma: no cover
            logger.warning("OpenAI generation aborted by worker signal: %s", exc)
            raise ValueError("Question generation request timed out") from exc
        except Exception as exc:  # pragma: no cover
            logger.warning("OpenAI generation failed, using local fallback: %s", exc)

    if source_backed_mode:
        raise ValueError("Source-backed mode requires model-generated citations")

    if topic not in TOPIC_FALLBACK_BANK or audience not in TOPIC_FALLBACK_BANK[topic]:
        raise ValueError(f"No local fallback bank for topic '{topic}'")
    audience_bank = TOPIC_FALLBACK_BANK[topic][audience]
    text, answer_text, difficulty = random.choice(audience_bank)
    return GeneratedQuestion(
        text=text,
        answer_text=answer_text,
        topic=topic,
        difficulty=difficulty,
    )


def create_question(
    audience: str,
    age_band: str | None = None,
    allowed_topics: list[str] | None = None,
    forced_topic: str | None = None,
    source_backed_mode: bool = False,
    max_attempts: int = 10,
) -> Question | None:
    topic_pool = sanitize_topics(allowed_topics) or list(ALLOWED_TOPICS)
    resolved_forced_topic = sanitize_custom_topic(forced_topic)
    is_custom_forced_topic = bool(resolved_forced_topic and not _is_topic_allowed(resolved_forced_topic))
    recently_used_hashes = _recently_used_question_hashes()
    recently_used_question_texts = _recently_used_question_text_canonicals()
    recently_used_answers = _recently_used_answer_canonicals()
    for _ in range(max(1, max_attempts)):
        try:
            payload = generate_question_payload(
                audience=audience,
                age_band=age_band,
                allowed_topics=topic_pool,
                forced_topic=resolved_forced_topic,
                source_backed_mode=source_backed_mode,
            )
        except Exception:
            continue
        if not _is_valid_payload(payload, require_source=source_backed_mode):
            continue
        if is_custom_forced_topic and _contains_custom_topic_phrase(payload.text, resolved_forced_topic):
            continue
        verification = _verify_generated_payload(
            payload=payload,
            audience=audience,
            age_band=age_band,
            source_backed_mode=source_backed_mode,
        )
        if not verification.approved:
            continue
        c_hash = canonical_hash(payload.text, payload.answer_text)
        if c_hash in recently_used_hashes:
            continue
        if canonicalize(payload.text) in recently_used_question_texts:
            continue
        if canonicalize(payload.answer_text) in recently_used_answers:
            continue

        question = Question.objects.create(
            audience=audience,
            age_band=age_band,
            text=payload.text,
            answer_text=payload.answer_text,
            topic=payload.topic,
            difficulty=_normalize_difficulty(audience, payload.difficulty),
            canonical_hash=c_hash,
            source_title=(payload.source_title or "").strip(),
            source_url=(payload.source_url or "").strip(),
            source_excerpt=(payload.source_excerpt or "").strip(),
        )
        approved, _ = moderate_question(question)
        if approved:
            return question
        question.delete()
    return None


def ensure_buffer(audience: str, age_band: str | None = None, target: int | None = None) -> int:
    if target is None:
        target = settings.QUESTION_BUFFER_TARGET
    ready_qs = QuestionBuffer.objects.filter(audience=audience, age_band=age_band, status="ready").select_related("question")
    for entry in ready_qs:
        if not _is_valid_question_instance(entry.question):
            entry.status = "rejected"
            entry.save(update_fields=["status"])
    ready_qs = QuestionBuffer.objects.filter(audience=audience, age_band=age_band, status="ready")
    deficit = target - ready_qs.count()
    created = 0
    for _ in range(max(deficit, 0)):
        question = create_question(audience=audience, age_band=age_band)
        if not question:
            continue
        QuestionBuffer.objects.create(audience=audience, age_band=age_band, question=question, status="ready")
        created += 1
    return created


def clear_question_cache() -> int:
    deleted, _ = QuestionBuffer.objects.all().delete()
    return deleted


def _game_ready_buffer_count(game: Game, audience: str) -> int:
    age_band = game.kid_age_band if audience == "kid" else None
    custom_topic = sanitize_custom_topic(game.custom_topic)
    allowed_topics = enabled_topics_for_game(game)
    qs = QuestionBuffer.objects.filter(audience=audience, age_band=age_band, status="ready")
    if game.source_backed_mode:
        qs = qs.exclude(question__source_url="")
    if custom_topic:
        qs = qs.filter(question__topic__iexact=custom_topic)
    else:
        qs = qs.filter(question__topic__in=allowed_topics)
    return qs.count()


def prefill_game_buffer(game: Game, target_per_audience: int = 3) -> dict[str, int]:
    if game.status != "active":
        return {"kid": 0, "parent": 0}

    custom_topic = sanitize_custom_topic(game.custom_topic)
    allowed_topics = enabled_topics_for_game(game)
    created = {"kid": 0, "parent": 0}
    next_turn_audience = "parent" if game.active_player == "kid" else "kid"
    audience_order = (next_turn_audience, game.active_player)

    for audience in audience_order:
        age_band = game.kid_age_band if audience == "kid" else None
        ready_count = _game_ready_buffer_count(game, audience=audience)
        deficit = max(0, target_per_audience - ready_count)

        for _ in range(deficit):
            question = create_question(
                audience=audience,
                age_band=age_band,
                allowed_topics=allowed_topics,
                forced_topic=custom_topic,
                source_backed_mode=game.source_backed_mode,
                max_attempts=5 if custom_topic else 4,
            )
            if not question:
                continue

            QuestionBuffer.objects.create(
                audience=audience,
                age_band=age_band,
                question=question,
                status="ready",
            )
            created[audience] += 1
    return created


def queue_game_prefill(game: Game, target_per_audience: int = 3) -> None:
    if not settings.ENABLE_BACKGROUND_CELERY:
        return
    if background_jobs_paused():
        return

    def _enqueue() -> None:
        try:
            from jobs.tasks import prefill_game_question_buffer

            prefill_game_question_buffer.delay(str(game.id), target_per_audience=target_per_audience)
        except Exception as exc:  # pragma: no cover
            logger.warning("Failed to queue game prefill for %s: %s", game.id, exc)

    try:
        transaction.on_commit(_enqueue)
    except Exception as exc:  # pragma: no cover
        logger.warning("Failed scheduling on_commit prefill for %s: %s", game.id, exc)


def _prefill_target_per_audience(game: Game, custom_mode: bool = False) -> int:
    if game.source_backed_mode:
        return 2
    return 1


def _question_used_in_game(game: Game, question: Question) -> bool:
    return GameQuestion.objects.filter(game=game, question__canonical_hash=question.canonical_hash).exists()


def _question_text_used_in_game(game: Game, question: Question) -> bool:
    return GameQuestion.objects.filter(
        game=game,
        question__text__iexact=question.text,
    ).exists()


def _similar_question_exists(game: Game, question: Question, threshold: float = 0.55) -> bool:
    prior_texts = GameQuestion.objects.filter(game=game).select_related("question").values_list("question__text", flat=True)
    return any(similarity_ratio(question.text, text) >= threshold for text in prior_texts)


def _seen_in_role_pool(game: Game, question: Question) -> bool:
    audience = question.audience
    return GameQuestion.objects.filter(
        game=game,
        question__audience=audience,
        question__canonical_hash=question.canonical_hash,
    ).exists() or GameQuestion.objects.filter(
        game=game,
        question__audience=audience,
        question__text__iexact=question.text,
    ).exists()


def _too_similar_to_previous_turn(game: Game, question: Question, threshold: float = 0.2) -> bool:
    """
    Enforce strong contrast between consecutive turns (kid vs parent).
    """
    last_turn = (
        GameQuestion.objects.filter(game=game)
        .select_related("question")
        .order_by("-turn_number")
        .first()
    )
    if not last_turn:
        return False

    prev_question = last_turn.question
    if not prev_question:
        return False

    prompt_similarity = similarity_ratio(prev_question.text, question.text)
    answer_similarity = similarity_ratio(prev_question.answer_text, question.answer_text)
    exact_answer_repeat = canonicalize(prev_question.answer_text) == canonicalize(question.answer_text)
    return exact_answer_repeat or max(prompt_similarity, answer_similarity) >= threshold


def _too_similar_to_reference_question(reference_question: Question | None, question: Question, threshold: float = 0.2) -> bool:
    if not reference_question:
        return False
    prompt_similarity = similarity_ratio(reference_question.text, question.text)
    answer_similarity = similarity_ratio(reference_question.answer_text, question.answer_text)
    exact_answer_repeat = canonicalize(reference_question.answer_text) == canonicalize(question.answer_text)
    return exact_answer_repeat or max(prompt_similarity, answer_similarity) >= threshold


def _last_topic_in_game(game: Game) -> str | None:
    last_turn = (
        GameQuestion.objects.filter(game=game)
        .select_related("question")
        .order_by("-turn_number")
        .first()
    )
    if not last_turn or not last_turn.question or not last_turn.question.topic:
        return None
    return last_turn.question.topic.strip().lower()


def _topic_counts_in_game(game: Game) -> dict[str, int]:
    counts: dict[str, int] = {}
    for topic in GameQuestion.objects.filter(game=game).values_list("question__topic", flat=True):
        key = (topic or "").strip().lower()
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
    return counts


def _balanced_topic_candidates(
    game: Game,
    allowed_topics: list[str],
    blocked_topic: str | None = None,
    include_blocked_in_counts: bool = False,
) -> list[str]:
    topic_pool = sanitize_topics(allowed_topics) or list(ALLOWED_TOPICS)
    if not topic_pool:
        return []

    topic_counts = _topic_counts_in_game(game)
    normalized_blocked = (blocked_topic or "").strip().lower()
    if include_blocked_in_counts and normalized_blocked:
        topic_counts[normalized_blocked] = topic_counts.get(normalized_blocked, 0) + 1

    candidate_topics = topic_pool
    if len(topic_pool) > 1 and normalized_blocked in topic_pool:
        candidate_topics = [topic for topic in topic_pool if topic != normalized_blocked]
    if not candidate_topics:
        candidate_topics = topic_pool

    min_count = min(topic_counts.get(topic, 0) for topic in candidate_topics)
    return [topic for topic in candidate_topics if topic_counts.get(topic, 0) == min_count]


def _prioritize_buffer_entries(game: Game, entries: list[QuestionBuffer]) -> list[QuestionBuffer]:
    if not entries:
        return entries

    topic_counts = _topic_counts_in_game(game)
    available_topics = sorted({(entry.question.topic or "").strip().lower() for entry in entries if entry.question.topic})
    if not available_topics:
        random.shuffle(entries)
        return entries

    last_topic = _last_topic_in_game(game)
    candidate_topics = [t for t in available_topics if t != last_topic] or available_topics
    min_count = min(topic_counts.get(t, 0) for t in candidate_topics)
    least_used_topics = [t for t in candidate_topics if topic_counts.get(t, 0) == min_count]
    chosen_topic = random.choice(least_used_topics)

    same_topic = [e for e in entries if (e.question.topic or "").strip().lower() == chosen_topic]
    other_topics = [e for e in entries if (e.question.topic or "").strip().lower() != chosen_topic]
    random.shuffle(same_topic)
    random.shuffle(other_topics)
    return same_topic + other_topics


def _time_remaining_seconds(game: Game) -> int:
    deadline = game.created_at + timedelta(seconds=settings.GAME_DURATION_SECONDS)
    remaining = int((deadline - timezone.now()).total_seconds())
    return max(0, remaining)


def _ensure_game_active(game: Game) -> None:
    if game.status != "active":
        raise ValueError("Game already ended")
    if _time_remaining_seconds(game) <= 0:
        end_game(game)
        raise GameExpiredError("Game timer expired")


def _sync_expired_state(game: Game) -> None:
    if game.status == "active" and _time_remaining_seconds(game) <= 0:
        end_game(game)


def _reserve_question_for_turn(
    game: Game,
    question: Question,
    audience: str,
    age_band: str | None,
    custom_mode: bool,
) -> Question:
    QuestionBuffer.objects.create(audience=audience, age_band=age_band, question=question, status="reserved")
    turn_state, _ = GameTurnState.objects.get_or_create(game=game)
    turn_state.current_question = question
    turn_state.answer_revealed = False
    turn_state.answered = False
    turn_state.is_correct = None
    turn_state.response_ms = 0
    turn_state.save()
    queue_game_prefill(game, target_per_audience=_prefill_target_per_audience(game, custom_mode=custom_mode))
    return question


def _reserve_custom_topic_repeat_fallback(
    game: Game,
    audience: str,
    age_band: str | None,
    custom_topic: str,
    custom_mode: bool,
) -> Question | None:
    recently_used_answers = _recently_used_answer_canonicals()
    audience_candidates = Question.objects.filter(
            audience=audience,
            age_band=age_band,
            topic__iexact=custom_topic,
        )
    universal_candidates = Question.objects.filter(topic__iexact=custom_topic)
    base_question = None
    for candidate in list(audience_candidates.order_by("-created_at")[:50]) + list(universal_candidates.order_by("-created_at")[:50]):
        if not _is_valid_question_instance(candidate, require_source=game.source_backed_mode):
            continue
        if _contains_custom_topic_phrase(candidate.text, custom_topic):
            continue
        if canonicalize(candidate.answer_text) in recently_used_answers:
            continue
        base_question = candidate
        break
    if not base_question:
        return None

    remix_text = f"Round {game.current_turn} remix: {base_question.text}"
    remix = Question.objects.create(
        audience=audience,
        age_band=age_band,
        text=remix_text,
        answer_text=base_question.answer_text,
        topic=base_question.topic,
        difficulty=base_question.difficulty,
        canonical_hash=canonical_hash(remix_text, base_question.answer_text),
        source_title=base_question.source_title,
        source_url=base_question.source_url,
        source_excerpt=base_question.source_excerpt,
    )
    approved, _ = moderate_question(remix)
    if not approved:
        remix.delete()
        return None
    return _reserve_question_for_turn(
        game=game,
        question=remix,
        audience=audience,
        age_band=age_band,
        custom_mode=custom_mode,
    )


def _reserve_emergency_math_fallback(
    game: Game,
    audience: str,
    age_band: str | None,
    custom_mode: bool,
    recently_used_hashes: set[str],
    recently_used_texts: set[str],
    recently_used_answers: set[str],
    preferred_topics: list[str] | None = None,
    blocked_topic: str | None = None,
    strict_topic_rotation: bool = False,
) -> Question | None:
    if game.source_backed_mode:
        return None

    topic_candidates = [topic for topic in (preferred_topics or []) if topic in TOPIC_FALLBACK_BANK]
    random.shuffle(topic_candidates)
    for topic in topic_candidates:
        if strict_topic_rotation and blocked_topic and topic == blocked_topic:
            continue
        audience_bank = list(TOPIC_FALLBACK_BANK.get(topic, {}).get(audience, []))
        random.shuffle(audience_bank)
        for text, answer_text, difficulty in audience_bank:
            if canonicalize(answer_text) in recently_used_answers:
                continue
            if canonicalize(text) in recently_used_texts:
                continue
            c_hash = canonical_hash(text, answer_text)
            if c_hash in recently_used_hashes:
                continue

            question = Question.objects.create(
                audience=audience,
                age_band=age_band,
                text=text,
                answer_text=answer_text,
                topic=topic,
                difficulty=_normalize_difficulty(audience, difficulty),
                canonical_hash=c_hash,
            )
            approved, _ = moderate_question(question)
            if not approved:
                question.delete()
                continue
            return _reserve_question_for_turn(
                game=game,
                question=question,
                audience=audience,
                age_band=age_band,
                custom_mode=custom_mode,
            )

    if strict_topic_rotation:
        return None
    if preferred_topics and "math-mental-arithmetic" not in preferred_topics:
        return None

    for _ in range(120):
        if audience == "kid":
            a = random.randint(4, 60)
            b = random.randint(3, 40)
            operation = random.choice(("plus", "minus"))
            if operation == "minus" and b > a:
                a, b = b, a
            answer_value = a + b if operation == "plus" else a - b
            text = f"What is {a} {operation} {b}?"
        else:
            operation = random.choice(("plus", "minus", "multiplied by"))
            if operation == "multiplied by":
                a = random.randint(6, 24)
                b = random.randint(4, 18)
                answer_value = a * b
            else:
                a = random.randint(20, 180)
                b = random.randint(8, 120)
                if operation == "minus" and b > a:
                    a, b = b, a
                answer_value = a + b if operation == "plus" else a - b
            text = f"What is {a} {operation} {b}?"

        answer_text = str(answer_value)
        if canonicalize(answer_text) in recently_used_answers:
            continue
        if canonicalize(text) in recently_used_texts:
            continue
        c_hash = canonical_hash(text, answer_text)
        if c_hash in recently_used_hashes:
            continue

        question = Question.objects.create(
            audience=audience,
            age_band=age_band,
            text=text,
            answer_text=answer_text,
            topic="math-mental-arithmetic",
            difficulty="easy" if audience == "kid" else "medium",
            canonical_hash=c_hash,
        )
        approved, _ = moderate_question(question)
        if not approved:
            question.delete()
            continue
        return _reserve_question_for_turn(
            game=game,
            question=question,
            audience=audience,
            age_band=age_band,
            custom_mode=custom_mode,
        )
    return None


@transaction.atomic
def prefetch_next_turn_question(game: Game) -> dict:
    game = Game.objects.select_for_update().get(id=game.id)
    _ensure_game_active(game)
    turn_state = GameTurnState.objects.select_for_update().get(game=game)
    if not turn_state.current_question or turn_state.answer_revealed:
        return {"prefetched": False, "reason": "question_not_active"}

    next_audience = "parent" if game.active_player == "kid" else "kid"
    age_band = game.kid_age_band if next_audience == "kid" else None
    allowed_topics = enabled_topics_for_game(game)
    custom_topic = sanitize_custom_topic(game.custom_topic)
    custom_mode = bool(custom_topic)
    current_topic = (turn_state.current_question.topic or "").strip().lower()
    strict_topic_rotation = (not custom_mode) and len(allowed_topics) > 1
    balanced_topics = (
        _balanced_topic_candidates(
            game=game,
            allowed_topics=allowed_topics,
            blocked_topic=current_topic,
            include_blocked_in_counts=True,
        )
        if not custom_mode
        else []
    )
    recently_used_hashes = _recently_used_question_hashes()
    recently_used_texts = _recently_used_question_text_canonicals()
    recently_used_answers = _recently_used_answer_canonicals()

    buffer_qs = QuestionBuffer.objects.select_for_update(skip_locked=True).filter(
        audience=next_audience,
        age_band=age_band,
        status="ready",
    )
    if game.source_backed_mode:
        buffer_qs = buffer_qs.exclude(question__source_url="")
    if custom_topic:
        buffer_qs = buffer_qs.filter(question__topic__iexact=custom_topic)
    else:
        target_topics = balanced_topics or allowed_topics
        buffer_qs = buffer_qs.filter(question__topic__in=target_topics)

    buffer_entries = list(
        buffer_qs
        .select_related("question")
        .order_by("created_at")[:80]
    )
    for entry in buffer_entries:
        question = entry.question
        if (
            not _is_valid_question_instance(question, require_source=game.source_backed_mode)
            or (custom_topic and _contains_custom_topic_phrase(question.text, custom_topic))
            or (
                strict_topic_rotation
                and current_topic
                and (question.topic or "").strip().lower() == current_topic
            )
            or question.canonical_hash in recently_used_hashes
            or canonicalize(question.text) in recently_used_texts
            or canonicalize(question.answer_text) in recently_used_answers
        ):
            entry.status = "rejected"
            entry.save(update_fields=["status"])
            continue
        return {"prefetched": False, "reason": "already_ready"}

    create_attempts = 4 if custom_mode else 3
    generation_rounds = 3 if custom_mode else 2
    generation_topics = [custom_topic] if custom_mode else (balanced_topics or allowed_topics)

    for _ in range(generation_rounds):
        forced_topic = custom_topic if custom_mode else random.choice(generation_topics)
        question = create_question(
            audience=next_audience,
            age_band=age_band,
            allowed_topics=generation_topics,
            forced_topic=forced_topic,
            source_backed_mode=game.source_backed_mode,
            max_attempts=create_attempts,
        )
        if not question:
            continue
        QuestionBuffer.objects.create(audience=next_audience, age_band=age_band, question=question, status="ready")
        return {"prefetched": True, "reason": "generated", "audience": next_audience}

    return {"prefetched": False, "reason": "generation_failed", "audience": next_audience}


@transaction.atomic
def reserve_next_question(game: Game, allow_sync_generation: bool = True) -> Question:
    _ensure_game_active(game)
    audience = game.active_player
    age_band = game.kid_age_band if audience == "kid" else None
    allowed_topics = enabled_topics_for_game(game)
    custom_topic = sanitize_custom_topic(game.custom_topic)
    custom_mode = bool(custom_topic)
    last_topic = _last_topic_in_game(game)
    strict_topic_rotation = (not custom_mode) and len(allowed_topics) > 1
    balanced_topics = (
        _balanced_topic_candidates(
            game=game,
            allowed_topics=allowed_topics,
            blocked_topic=last_topic,
            include_blocked_in_counts=False,
        )
        if not custom_mode
        else []
    )
    recently_used_hashes = _recently_used_question_hashes()
    recently_used_texts = _recently_used_question_text_canonicals()
    recently_used_answers = _recently_used_answer_canonicals()
    # Keep sync request latency bounded; deeper retries happen in background prefill.
    first_turn = not GameQuestion.objects.filter(game=game).exists()
    if game.source_backed_mode:
        create_attempts = 4 if first_turn else 2
        generation_rounds = 2 if first_turn else 1
    elif custom_mode:
        create_attempts = 4
        generation_rounds = 5
    elif first_turn:
        create_attempts = 3
        generation_rounds = 3
    else:
        create_attempts = 2
        generation_rounds = 2

    buffer_qs = QuestionBuffer.objects.select_for_update(skip_locked=True).filter(
        audience=audience,
        age_band=age_band,
        status="ready",
    )
    if game.source_backed_mode:
        buffer_qs = buffer_qs.exclude(question__source_url="")
    if custom_topic:
        buffer_qs = buffer_qs.filter(question__topic__iexact=custom_topic)
    else:
        target_topics = balanced_topics or allowed_topics
        buffer_qs = buffer_qs.filter(question__topic__in=target_topics)
    buffer_entries = list(
        buffer_qs
        .select_related("question")
        .order_by("created_at")[:200]
    )
    buffer_entries = _prioritize_buffer_entries(game, buffer_entries)

    for entry in buffer_entries:
        question = entry.question
        if (
            not _is_valid_question_instance(question, require_source=game.source_backed_mode)
            or (custom_topic and _contains_custom_topic_phrase(question.text, custom_topic))
            or (
                strict_topic_rotation
                and last_topic
                and (question.topic or "").strip().lower() == last_topic
            )
            or question.canonical_hash in recently_used_hashes
            or canonicalize(question.text) in recently_used_texts
            or canonicalize(question.answer_text) in recently_used_answers
        ):
            entry.status = "rejected"
            entry.save(update_fields=["status"])
            continue

        entry.status = "reserved"
        entry.save(update_fields=["status"])
        return _reserve_question_for_turn(
            game=game,
            question=question,
            audience=audience,
            age_band=age_band,
            custom_mode=custom_mode,
        )

    if not allow_sync_generation:
        queue_game_prefill(game, target_per_audience=_prefill_target_per_audience(game, custom_mode=custom_mode))
        raise ValueError("No pre-generated question ready yet. Please retry.")

    generation_topics = [custom_topic] if custom_mode else (balanced_topics or allowed_topics)
    for _ in range(generation_rounds):
        forced_topic = custom_topic if custom_mode else random.choice(generation_topics)
        question = create_question(
            audience=audience,
            age_band=age_band,
            allowed_topics=generation_topics,
            forced_topic=forced_topic,
            source_backed_mode=game.source_backed_mode,
            max_attempts=create_attempts,
        )
        if not question:
            continue

        return _reserve_question_for_turn(
            game=game,
            question=question,
            audience=audience,
            age_band=age_band,
            custom_mode=custom_mode,
        )

    if custom_mode:
        fallback_question = _reserve_custom_topic_repeat_fallback(
            game=game,
            audience=audience,
            age_band=age_band,
            custom_topic=custom_topic or "",
            custom_mode=custom_mode,
        )
        if fallback_question:
            return fallback_question
        raise ValueError("Unable to generate a question for this turn. Please try again.")
    emergency_question = _reserve_emergency_math_fallback(
        game=game,
        audience=audience,
        age_band=age_band,
        custom_mode=custom_mode,
        recently_used_hashes=recently_used_hashes,
        recently_used_texts=recently_used_texts,
        recently_used_answers=recently_used_answers,
        preferred_topics=(balanced_topics or allowed_topics),
        blocked_topic=last_topic,
        strict_topic_rotation=strict_topic_rotation,
    )
    if emergency_question:
        return emergency_question
    raise ValueError("Unable to generate a question for this turn")


@transaction.atomic
def create_game(
    session_token: str,
    kid_age_band: str,
    enabled_topics: list[str] | None = None,
    custom_topic: str | None = None,
    source_backed_mode: bool = False,
) -> Game:
    resolved_custom_topic = sanitize_custom_topic(custom_topic)
    selected_topics = sanitize_topics(enabled_topics) or list(ALLOWED_TOPICS)
    if not resolved_custom_topic and len(selected_topics) < 2:
        raise ValueError("Select at least two topics unless using a custom category")
    game = Game.objects.create(
        session_token=session_token,
        kid_age_band=kid_age_band,
        enabled_topics=selected_topics,
        custom_topic=resolved_custom_topic,
        source_backed_mode=source_backed_mode,
        active_player=random.choice(["kid", "parent"]),
    )
    PlayerState.objects.create(game=game, role="kid", score=0)
    PlayerState.objects.create(game=game, role="parent", score=0)
    reserve_next_question(game, allow_sync_generation=True)
    return game


def update_game_topics(game: Game, enabled_topics: list[str]) -> Game:
    if sanitize_custom_topic(game.custom_topic):
        raise ValueError("Topic settings are disabled for custom quiz mode")
    sanitized = sanitize_topics(enabled_topics)
    if len(sanitized) < 2:
        raise ValueError("Select at least two topics unless using a custom category")
    game.enabled_topics = sanitized
    game.save(update_fields=["enabled_topics"])
    return game


def reveal_answer(game: Game) -> dict:
    _ensure_game_active(game)
    turn_state = game.turn_state
    if not turn_state.current_question:
        raise ValueError("No active question")

    question = turn_state.current_question
    if not turn_state.answered:
        turn_state.answer_revealed = True
        turn_state.answered = True
        turn_state.is_correct = None
        turn_state.response_ms = 0
        turn_state.save(update_fields=["answer_revealed", "answered", "is_correct", "response_ms", "updated_at"])
        GameQuestion.objects.get_or_create(
            game=game,
            turn_number=game.current_turn,
            defaults={
                "question": question,
                "answered_correctly": False,
                "response_ms": 0,
            },
        )
        QuestionBuffer.objects.filter(question=question, status="reserved").update(status="used")
    elif not turn_state.answer_revealed:
        turn_state.answer_revealed = True
        turn_state.save(update_fields=["answer_revealed", "updated_at"])

    return {
        "question_id": turn_state.current_question.id,
        "answer_text": turn_state.current_question.answer_text,
        "source_title": turn_state.current_question.source_title or None,
        "source_url": turn_state.current_question.source_url or None,
        "source_excerpt": turn_state.current_question.source_excerpt or None,
    }


@transaction.atomic
def advance_turn(game: Game, allow_sync_generation: bool = True) -> Question:
    game = Game.objects.select_for_update().get(id=game.id)
    _ensure_game_active(game)
    turn_state = GameTurnState.objects.select_for_update().get(game=game)
    if not turn_state.answered:
        raise ValueError("Current question must be answered before advancing")

    game.current_turn += 1
    game.active_player = "parent" if game.active_player == "kid" else "kid"
    game.save(update_fields=["current_turn", "active_player"])
    resolved_sync_generation = bool(allow_sync_generation)
    return reserve_next_question(game, allow_sync_generation=resolved_sync_generation)


def end_game(game: Game) -> None:
    game.status = "ended"
    game.ended_at = timezone.now()
    game.save(update_fields=["status", "ended_at"])


def game_to_dict(game: Game) -> dict:
    _sync_expired_state(game)
    game.refresh_from_db(
        fields=[
            "status",
            "active_player",
            "current_turn",
            "created_at",
            "ended_at",
            "enabled_topics",
            "custom_topic",
            "source_backed_mode",
        ]
    )
    kid_score = PlayerState.objects.get(game=game, role="kid").score
    parent_score = PlayerState.objects.get(game=game, role="parent").score
    questions_answered = GameQuestion.objects.filter(game=game).count()
    turn_state = GameTurnState.objects.filter(game=game).select_related("current_question").first()
    current_question = None
    if turn_state and turn_state.current_question:
        q = turn_state.current_question
        current_question = {
            "id": str(q.id),
            "text": q.text,
            "answer_revealed": turn_state.answer_revealed,
            "answer_text": q.answer_text if turn_state.answer_revealed else None,
            "audience": q.audience,
            "difficulty": q.difficulty,
            "topic": q.topic,
            "hash": q.canonical_hash,
            "source_title": q.source_title if turn_state.answer_revealed else None,
            "source_url": q.source_url if turn_state.answer_revealed else None,
            "source_excerpt": q.source_excerpt if turn_state.answer_revealed else None,
        }
    return {
        "id": str(game.id),
        "active_player": game.active_player,
        "kid_score": kid_score,
        "parent_score": parent_score,
        "questions_answered": questions_answered,
        "time_remaining_sec": _time_remaining_seconds(game),
        "game_duration_sec": settings.GAME_DURATION_SECONDS,
        "available_topics": list_available_topics(),
        "enabled_topics": enabled_topics_for_game(game),
        "custom_topic": sanitize_custom_topic(game.custom_topic),
        "source_backed_mode": bool(game.source_backed_mode),
        "status": game.status,
        "current_question": current_question,
    }


def result_to_dict(game: Game) -> dict:
    _sync_expired_state(game)
    questions_answered = GameQuestion.objects.filter(game=game).count()
    kid_score = PlayerState.objects.get(game=game, role="kid").score
    parent_score = PlayerState.objects.get(game=game, role="parent").score
    if kid_score > parent_score:
        winner = "kid"
    elif parent_score > kid_score:
        winner = "parent"
    else:
        winner = "tie"
    return {
        "game_id": str(game.id),
        "kid_score": kid_score,
        "parent_score": parent_score,
        "winner": winner,
        "questions_answered": questions_answered,
        "game_duration_sec": settings.GAME_DURATION_SECONDS,
    }
