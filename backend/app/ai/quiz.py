"""The quiz job (WBS-5.4, FR-22, summary-quiz.md sections 1, 2 and 4).

The worker runs `run_quiz` for a `quiz` job:

1. Verify all originally selected sources are still ready and load their passages
   (`app.ai.generation`) together with the course curriculum topics.
2. Ask the model for 5 to 10 grounded multiple-choice questions via the gateway. Make one
   corrective request if the JSON or grounding is invalid and at least 35 seconds remain.
3. Validate every question (4 distinct options, 1 correct, valid topic and passage refs),
   shuffle the option order, and save questions/options atomically if this attempt still
   owns the job.

Each known failure raises `JobError` with the standard code and Turkish message of section 1.2.
"""

import json
import logging
import random
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select

from app.ai import gateway as ai_gateway
from app.ai.gateway import Answer, GatewayError, TokenLimitReached
from app.ai.gateway.core import JOB_MIN_LEFT
from app.ai.generation import PromptPassage, load_passages
from app.ai.prompts.quiz import (
    MAX_QUESTIONS,
    MIN_QUESTIONS,
    PromptTopic,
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
)
from app.db.session import session_factory
from app.services.sources.access import usable_by
from app.worker.runner import HANDLERS, MESSAGES, JobError

# One corrective request if invalid JSON arrives with enough budget left (section 1.1 & 3.2).
CORRECTION_MIN_LEFT = 35.0
OPTION_COUNT = 4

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
    """The model answer failed schema, option, or grounding validation (`invalid_ai_output`)."""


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


def _error(code: str) -> JobError:
    return JobError(code, ERRORS.get(code) or MESSAGES[code])


def _seconds_left(deadline: datetime) -> float:
    return (deadline - datetime.now(UTC)).total_seconds()


def _parse_ref(raw: object, pattern: re.Pattern[str], label: str) -> int:
    if not isinstance(raw, str):
        raise InvalidQuiz(f"{label} must be a string.")
    match = pattern.match(raw.strip())
    if not match:
        raise InvalidQuiz(f"Invalid {label}: {raw!r}.")
    return int(match.group(1))


def parse_quiz(
    text: str,
    passages: dict[int, PromptPassage],
    topics: dict[int, PromptTopic],
    *,
    rng: random.Random | None = None,
) -> list[ValidatedQuestion]:
    """Validate model JSON against section 4.1/4.2 rules and shuffle each question's options."""
    fenced = _FENCE.match(text)
    try:
        payload = json.loads(fenced.group(1) if fenced else text)
    except ValueError as error:
        raise InvalidQuiz(f"The answer is not valid JSON: {error}") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("questions"), list):
        raise InvalidQuiz('The JSON object must contain a "questions" list.')

    raw_questions = payload["questions"]
    if len(raw_questions) < MIN_QUESTIONS:
        raise InvalidQuiz(f"Expected at least {MIN_QUESTIONS} questions, got {len(raw_questions)}.")

    shuffler = rng if rng is not None else random.Random()
    validated: list[ValidatedQuestion] = []
    # Keep at most MAX_QUESTIONS valid items, rejecting any invalid citation/topic/options.
    for index, item in enumerate(raw_questions[:MAX_QUESTIONS], start=1):
        if not isinstance(item, dict):
            raise InvalidQuiz(f"Question {index} must be an object.")
        q_text = item.get("text")
        if not isinstance(q_text, str) or not q_text.strip():
            raise InvalidQuiz(f"Question {index} has empty text.")

        topic_num = _parse_ref(item.get("topic_ref"), _TOPIC_REF, "topic_ref")
        topic = topics.get(topic_num)
        if topic is None:
            raise InvalidQuiz(f"Question {index} references unknown topic T{topic_num}.")

        passage_num = _parse_ref(item.get("passage_ref"), _PASSAGE_REF, "passage_ref")
        passage = passages.get(passage_num)
        if passage is None:
            raise InvalidQuiz(f"Question {index} references unknown passage P{passage_num}.")

        raw_options = item.get("options")
        if not isinstance(raw_options, list) or len(raw_options) != OPTION_COUNT:
            raise InvalidQuiz(f"Question {index} must have exactly {OPTION_COUNT} options.")

        options: list[ValidatedOption] = []
        seen_texts: set[str] = set()
        correct_count = 0
        for opt_index, raw_opt in enumerate(raw_options, start=1):
            if not isinstance(raw_opt, dict):
                raise InvalidQuiz(f"Question {index} option {opt_index} must be an object.")
            opt_text = raw_opt.get("text")
            is_correct = raw_opt.get("is_correct")
            if not isinstance(opt_text, str) or not opt_text.strip():
                raise InvalidQuiz(f"Question {index} option {opt_index} has empty text.")
            if type(is_correct) is not bool:
                raise InvalidQuiz(
                    f"Question {index} option {opt_index} is_correct must be a boolean."
                )
            cleaned = opt_text.strip()
            normalized = cleaned.casefold()
            if normalized in seen_texts:
                raise InvalidQuiz(f"Question {index} has duplicate option text.")
            seen_texts.add(normalized)
            if is_correct:
                correct_count += 1
            options.append(ValidatedOption(text=cleaned, is_correct=is_correct))

        if correct_count != 1:
            raise InvalidQuiz(
                f"Question {index} must have exactly 1 correct option, got {correct_count}."
            )

        shuffler.shuffle(options)
        validated.append(
            ValidatedQuestion(
                text=q_text.strip(),
                topic_id=topic.id,
                passage_id=passage.id,
                options=tuple(options),
            )
        )

    return validated


async def run_quiz(job: Job, deadline: datetime | None) -> None:
    assert deadline is not None  # A quiz job has the 2-minute limit (runner.TIME_LIMITED).
    async with session_factory()() as session:
        quiz = await session.scalar(select(Quiz).where(Quiz.job_id == job.id))
        if quiz is None:
            return  # The student deleted the account while the job waited.
        course = await session.get(Course, quiz.course_id)
        if course is None:
            return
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

    target_count = target_question_count(len(passages))
    messages = quiz_messages(course.name, passages, prompt_topics, target_count=target_count)
    answer = await _ask(job, course.id, messages, deadline)
    try:
        questions = parse_quiz(answer.text, by_passage, by_topic)
    except InvalidQuiz as error:
        if _seconds_left(deadline) < CORRECTION_MIN_LEFT:
            raise _error("invalid_ai_output") from error
        log.warning("Quiz job %s: invalid answer, one corrective request.", job.id)
        messages += correction_message(answer.text, str(error)[:500])
        answer = await _ask(job, course.id, messages, deadline)
        try:
            questions = parse_quiz(answer.text, by_passage, by_topic)
        except InvalidQuiz as second:
            raise _error("invalid_ai_output") from second

    await _save(job, quiz.id, questions)


async def _ask(job: Job, course_id: uuid.UUID, messages: list[dict], deadline: datetime) -> Answer:
    try:
        return await ai_gateway.get_gateway().complete(
            job.user_id, "quiz", messages, deadline, job.id, course_id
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
