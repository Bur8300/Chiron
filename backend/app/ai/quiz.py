"""The quiz job (WBS-5.4, FR-22, summary-quiz.md sections 1, 2 and 4).

The worker runs `run_quiz` for a `quiz` job:

1. Verify all originally selected sources are still ready and load their passages
   (`app.ai.generation`) together with the course curriculum topics.
2. Ask the model for 5 to 10 grounded multiple-choice questions calibrated to the quiz's
   Bloom difficulty profile via the gateway (`response_format={"type": "json_object"}`).
   Retry up to 2 times with concise Pydantic validation feedback if at least 35 seconds remain.
3. Validate every question (4 distinct options, 1 correct, valid topic and passage refs,
   valid Bloom difficulty distribution), shuffle the option order, and save questions/options
   atomically if this attempt still owns the job.

Each known failure raises `JobError` with the standard code and Turkish message of section 1.2.
"""

import json
import logging
import math
import random
import re
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator
from redis.exceptions import RedisError
from sqlalchemy import delete, select

from app.ai import gateway as ai_gateway
from app.ai.gateway import Answer, GatewayError, TokenLimitReached
from app.ai.gateway.core import JOB_MIN_LEFT
from app.ai.generation import PromptPassage, load_passages
from app.ai.prompts.quiz import (
    MAX_QUESTIONS,
    MIN_QUESTIONS,
    DifficultyProfile,
    PromptTopic,
    QuestionDifficulty,
    correction_message,
    quiz_messages,
    target_question_count,
)
from app.db.models import (
    Course,
    Job,
    Quiz,
    QuizOption,
    QuizQuestion,
    QuizSource,
    Source,
    Topic,
    Unit,
    User,
)
from app.db.session import session_factory
from app.services.sources.access import usable_by
from app.worker import queue
from app.worker.runner import HANDLERS, MESSAGES, JobError

# Corrective retries if invalid JSON/schema/grounding arrives with enough budget left.
CORRECTION_MIN_LEFT = 35.0
MAX_CORRECTION_RETRIES = 2
OPTION_COUNT = 4
QUIZ_COUNT_KEY_PREFIX = "chiron:quiz_count:"
QUIZ_COUNT_TTL_SECONDS = 3600
JSON_RESPONSE_FORMAT = {"type": "json_object"}

_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)
_PASSAGE_REF = re.compile(r"^\[?P(\d+)\]?$")
_TOPIC_REF = re.compile(r"^\[?T(\d+)\]?$")

# Section 1.2. `timeout` and `internal_error` come from the runner.
ERRORS = {
    "invalid_ai_output": "Üretilen içerik doğrulanamadı. Lütfen tekrar deneyin.",
    "ai_unavailable": (
        "Yapay zeka servisi şu an yanıt vermiyor. Lütfen daha sonra tekrar deneyin."
    ),
    "token_limit_reached": "Aylık yapay zeka kullanım sınırına ulaştınız.",
    "source_not_ready": "Seçtiğin kaynaklardan biri silindi ya da hazır değil.",
}

log = logging.getLogger(__name__)


class InvalidQuiz(Exception):
    """The model answer failed schema, option, difficulty, or grounding validation."""


@dataclass(frozen=True)
class ValidatedOption:
    text: str
    is_correct: bool


@dataclass(frozen=True)
class ValidatedQuestion:
    text: str
    topic_id: uuid.UUID
    passage_id: uuid.UUID
    options: tuple[ValidatedOption, ...]
    difficulty: QuestionDifficulty | None = None


class _OptionDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str
    is_correct: StrictBool

    @field_validator("text")
    @classmethod
    def _non_empty_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("option text must be a non-empty string")
        return value.strip()


class _QuestionDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str
    topic_ref: str
    passage_ref: str
    difficulty: QuestionDifficulty | None = None
    options: list[_OptionDraft] = Field(min_length=OPTION_COUNT, max_length=OPTION_COUNT)

    @field_validator("text")
    @classmethod
    def _non_empty_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("question text must be a non-empty string")
        return value.strip()

    @field_validator("topic_ref")
    @classmethod
    def _valid_topic_ref(cls, value: str) -> str:
        if not isinstance(value, str) or not _TOPIC_REF.match(value.strip()):
            raise ValueError(f"invalid topic_ref {value!r}; expected T#")
        return value.strip()

    @field_validator("passage_ref")
    @classmethod
    def _valid_passage_ref(cls, value: str) -> str:
        if not isinstance(value, str) or not _PASSAGE_REF.match(value.strip()):
            raise ValueError(f"invalid passage_ref {value!r}; expected P#")
        return value.strip()

    @field_validator("options")
    @classmethod
    def _distinct_and_single_correct(cls, options: list[_OptionDraft]) -> list[_OptionDraft]:
        seen: set[str] = set()
        correct = 0
        for option in options:
            normalized = option.text.casefold()
            if normalized in seen:
                raise ValueError("duplicate option text")
            seen.add(normalized)
            if option.is_correct:
                correct += 1
        if correct != 1:
            raise ValueError(f"must have exactly 1 correct option, got {correct}")
        return options


class _QuizDraftPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    questions: list[_QuestionDraft] = Field(min_length=MIN_QUESTIONS)


def _error(code: str) -> JobError:
    return JobError(code, ERRORS.get(code) or MESSAGES[code])


def _seconds_left(deadline: datetime) -> float:
    return (deadline - datetime.now(UTC)).total_seconds()


def _format_validation_error(error: ValidationError) -> str:
    parts: list[str] = []
    for item in error.errors()[:5]:
        loc = ".".join(str(segment) for segment in item.get("loc", ()))
        msg = item.get("msg", "invalid value")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts) or "invalid quiz schema"


def _parse_ref_index(ref: str, pattern: re.Pattern[str]) -> int:
    match = pattern.match(ref)
    assert match is not None
    return int(match.group(1))


def _check_difficulty_distribution(
    difficulties: list[QuestionDifficulty],
    profile: DifficultyProfile,
) -> None:
    total = len(difficulties)
    counts = Counter(difficulties)
    easy = counts["easy"]
    medium = counts["medium"]
    hard = counts["hard"]
    majority = math.ceil(total * 0.5)

    if profile == "balanced":
        max_single = math.ceil(total * 0.6)
        if easy < 1 or medium < 1 or hard < 1:
            raise InvalidQuiz(
                "Difficulty profile 'balanced' requires at least 1 easy, 1 medium, and 1 hard "
                f"question; got easy={easy}, medium={medium}, hard={hard}."
            )
        if max(easy, medium, hard) > max_single:
            raise InvalidQuiz(
                f"Difficulty profile 'balanced' allows at most {max_single} questions in one tier; "
                f"got easy={easy}, medium={medium}, hard={hard}."
            )
    elif profile == "easy":
        if hard > 0 or easy < majority:
            raise InvalidQuiz(
                f"Difficulty profile 'easy' requires 0 hard and at least {majority} easy "
                f"questions; got easy={easy}, medium={medium}, hard={hard}."
            )
    elif profile == "medium":
        if medium < majority:
            raise InvalidQuiz(
                f"Difficulty profile 'medium' requires at least {majority} medium questions; "
                f"got easy={easy}, medium={medium}, hard={hard}."
            )
    elif profile == "hard":
        if easy > 0 or hard < majority:
            raise InvalidQuiz(
                f"Difficulty profile 'hard' requires 0 easy and at least {majority} hard "
                f"questions; got easy={easy}, medium={medium}, hard={hard}."
            )


def parse_quiz(
    text: str,
    passages: dict[int, PromptPassage],
    topics: dict[int, PromptTopic],
    *,
    rng: random.Random | None = None,
    difficulty_profile: DifficultyProfile | None = None,
    expected_count: int | None = None,
) -> list[ValidatedQuestion]:
    """Validate model JSON with Pydantic v2, check grounding and Bloom profile, and shuffle."""
    fenced = _FENCE.match(text)
    try:
        raw_payload = json.loads(fenced.group(1) if fenced else text)
    except ValueError as error:
        raise InvalidQuiz(f"The answer is not valid JSON: {error}") from error
    if not isinstance(raw_payload, dict) or not isinstance(raw_payload.get("questions"), list):
        raise InvalidQuiz('The JSON object must contain a "questions" list.')

    # Cap to MAX_QUESTIONS before validating so extra trailing items do not reject a valid 10-item
    # prefix, while still rejecting payloads with fewer than MIN_QUESTIONS items.
    limit = expected_count or MAX_QUESTIONS
    trimmed_payload = {**raw_payload, "questions": raw_payload["questions"][:limit]}
    if expected_count is not None and len(trimmed_payload["questions"]) < expected_count:
        raise InvalidQuiz(f"The quiz must have exactly {expected_count} questions.")
    try:
        draft = _QuizDraftPayload.model_validate(trimmed_payload)
    except ValidationError as error:
        raise InvalidQuiz(_format_validation_error(error)) from error

    shuffler = rng if rng is not None else random.Random()
    validated: list[ValidatedQuestion] = []
    difficulties: list[QuestionDifficulty] = []

    for index, item in enumerate(draft.questions, start=1):
        topic_num = _parse_ref_index(item.topic_ref, _TOPIC_REF)
        topic = topics.get(topic_num)
        if topic is None:
            raise InvalidQuiz(f"Question {index} references unknown topic T{topic_num}.")

        passage_num = _parse_ref_index(item.passage_ref, _PASSAGE_REF)
        passage = passages.get(passage_num)
        if passage is None:
            raise InvalidQuiz(f"Question {index} references unknown passage P{passage_num}.")

        if difficulty_profile is not None:
            if item.difficulty is None:
                raise InvalidQuiz(
                    f"Question {index} is missing 'difficulty' ('easy', 'medium', or 'hard')."
                )
            difficulties.append(item.difficulty)

        options = [
            ValidatedOption(text=opt.text, is_correct=opt.is_correct) for opt in item.options
        ]
        shuffler.shuffle(options)
        validated.append(
            ValidatedQuestion(
                text=item.text,
                topic_id=topic.id,
                passage_id=passage.id,
                options=tuple(options),
                difficulty=item.difficulty,
            )
        )

    if difficulty_profile is not None:
        _check_difficulty_distribution(difficulties, difficulty_profile)

    return validated


async def _load_requested_count(quiz_id: uuid.UUID) -> int | None:
    """Read the optional teacher-requested question count hint stored in Redis."""
    try:
        async with queue.connect() as redis:
            raw = await redis.get(f"{QUIZ_COUNT_KEY_PREFIX}{quiz_id}")
    except (KeyError, RedisError):
        return None
    if raw is None:
        return None
    try:
        count = int(raw)
    except ValueError:
        return None
    return min(MAX_QUESTIONS, max(MIN_QUESTIONS, count))


async def run_quiz(job: Job, deadline: datetime | None) -> None:
    assert deadline is not None  # A quiz job has the 2-minute limit (runner.TIME_LIMITED).
    async with session_factory()() as session:
        quiz = await session.scalar(select(Quiz).where(Quiz.job_id == job.id))
        if quiz is None:
            return  # The owner deleted the account while the job waited.
        course = await session.get(Course, quiz.course_id)
        if course is None:
            return
        owner_role = await session.scalar(select(User.role).where(User.id == job.user_id))
        sources = list(
            await session.scalars(
                select(Source)
                .join(QuizSource, QuizSource.source_id == Source.id)
                .where(
                    QuizSource.quiz_id == quiz.id,
                    Source.status == "ready",
                    usable_by(job.user_id),
                )
                .order_by(Source.created_at, Source.id)
            )
        )
        # A source was deleted or became unready, or the student lost the access to a shared
        # source, after the job started (summary-quiz.md 1.2 rule 2; sources.md 5.6).
        if len(sources) != quiz.source_count:
            raise _error("source_not_ready")
        passages = await load_passages(session, [source.id for source in sources])
        topic_rows = (
            await session.execute(
                select(Topic.id, Topic.name, Unit.name)
                .join(Unit, Topic.unit_id == Unit.id)
                .where(Unit.course_id == quiz.course_id)
                .order_by(Unit.position, Topic.position, Topic.id)
            )
        ).all()

    if not passages:
        raise _error("source_not_ready")
    if not topic_rows:
        raise _error("invalid_ai_output")

    by_passage = {passage.index: passage for passage in passages}
    prompt_topics = [
        PromptTopic(index=idx, id=topic_id, name=topic_name, unit_name=unit_name)
        for idx, (topic_id, topic_name, unit_name) in enumerate(topic_rows, start=1)
    ]
    by_topic = {topic.index: topic for topic in prompt_topics}

    requested_count = await _load_requested_count(quiz.id)
    target_count = (
        requested_count if requested_count is not None else target_question_count(len(passages))
    )
    profile: DifficultyProfile = quiz.difficulty_profile  # type: ignore[assignment]
    purpose = "teacher_quiz" if owner_role == "teacher" else "quiz"

    messages = quiz_messages(
        course.name,
        passages,
        prompt_topics,
        target_count=target_count,
        difficulty_profile=profile,
    )
    answer = await _ask(job, purpose, quiz.course_id, messages, deadline)
    questions: list[ValidatedQuestion] | None = None
    for attempt in range(MAX_CORRECTION_RETRIES + 1):
        try:
            questions = parse_quiz(
                answer.text,
                by_passage,
                by_topic,
                difficulty_profile=profile,
                expected_count=requested_count,
            )
            break
        except InvalidQuiz as error:
            if attempt >= MAX_CORRECTION_RETRIES or _seconds_left(deadline) < CORRECTION_MIN_LEFT:
                raise _error("invalid_ai_output") from error
            log.warning(
                "Quiz job %s: invalid answer (retry %d/%d), sending corrective request.",
                job.id,
                attempt + 1,
                MAX_CORRECTION_RETRIES,
            )
            messages += correction_message(answer.text, str(error)[:500])
            answer = await _ask(job, purpose, quiz.course_id, messages, deadline)

    assert questions is not None
    await _save(job, quiz.id, questions)


async def _ask(
    job: Job,
    purpose: str,
    course_id: uuid.UUID,
    messages: list[dict],
    deadline: datetime,
) -> Answer:
    try:
        return await ai_gateway.get_gateway().complete(
            job.user_id,
            purpose,
            messages,
            deadline,
            job.id,
            course_id,
            response_format=JSON_RESPONSE_FORMAT,
        )
    except TokenLimitReached as error:
        raise _error("token_limit_reached") from error
    except GatewayError as error:
        if _seconds_left(deadline) < JOB_MIN_LEFT:
            raise _error("timeout") from error
        raise _error("ai_unavailable") from error


async def _save(job: Job, quiz_id: uuid.UUID, questions: list[ValidatedQuestion]) -> None:
    """Persist validated questions and options only if this attempt still owns the job."""
    async with session_factory()() as session:
        # Lock order of deletion.py / summary.py: the job first, then the quiz.
        owner = await session.scalar(
            select(Job.id)
            .where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
            .with_for_update()
        )
        quiz = await session.scalar(select(Quiz).where(Quiz.id == quiz_id).with_for_update())
        if owner is None or quiz is None:
            await session.commit()
            return
        # Defensive cleanup if an earlier failed/swept attempt left partial data.
        await session.execute(delete(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id))
        await session.flush()
        for q_pos, item in enumerate(questions, start=1):
            question = QuizQuestion(
                quiz_id=quiz.id,
                position=q_pos,
                text=item.text,
                topic_id=item.topic_id,
                passage_id=item.passage_id,
                difficulty=item.difficulty,
            )
            session.add(question)
            await session.flush()
            session.add_all(
                QuizOption(
                    question_id=question.id,
                    position=o_pos,
                    text=option.text,
                    is_correct=option.is_correct,
                )
                for o_pos, option in enumerate(item.options, start=1)
            )
        await session.commit()


HANDLERS["quiz"] = run_quiz
