"""Quiz endpoints of the contract (WBS-5.4, FR-22 to FR-24, summary-quiz.md section 4).

createQuiz starts a `quiz` job. The worker generates and validates 5 to 10 grounded questions
(app/ai/quiz.py). Before submission, `getQuiz` hides `is_correct` and omits `result`.
`submitQuiz` grades answers once in a transaction, stores per-question answers and overall
score, and returns per-question citations and per-topic scores.
"""

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import Gateway, get_gateway
from app.ai.prompts.quiz import DifficultyProfile, QuestionDifficulty
from app.api.deps import OwnCourse, Session, Student
from app.api.jobs import JobOut
from app.api.problems import ProblemError, check_token_limit
from app.api.summaries import SourceSelection, check_selection, lock_user
from app.db.models import (
    Job,
    Passage,
    Quiz,
    QuizAnswer,
    QuizAssignment,
    QuizAttempt,
    QuizOption,
    QuizQuestion,
    QuizSource,
    Source,
    Topic,
    Unit,
    User,
)
from app.worker import queue

router = APIRouter(prefix="/api/v1", tags=["quizzes"])


class TopicOut(BaseModel):
    """Contract schema `Topic`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class LocationOut(BaseModel):
    """Contract schema `Location`: only the field for the source format is set."""

    page: int | None = None
    slide: int | None = None
    heading: str | None = None


class CitationOut(BaseModel):
    """Contract schema `Citation`."""

    marker: int
    passage_id: uuid.UUID
    source_id: uuid.UUID
    source_file_name: str
    location: LocationOut


class QuizOptionOut(BaseModel):
    """Contract schema `QuizOption` (never exposes `is_correct`, FR-23)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str


class QuizQuestionOut(BaseModel):
    """Contract schema `QuizQuestion`."""

    id: uuid.UUID
    text: str
    topic: TopicOut
    difficulty: QuestionDifficulty | None = None
    options: list[QuizOptionOut]


class QuizQuestionResultOut(BaseModel):
    """One graded question inside contract schema `QuizResult`."""

    question_id: uuid.UUID
    selected_option_id: uuid.UUID | None
    correct_option_id: uuid.UUID
    is_correct: bool
    citation: CitationOut | None


class TopicScoreOut(BaseModel):
    """Per-topic score entry inside contract schema `QuizResult` (FR-24)."""

    topic: TopicOut
    correct: int
    total: int


class QuizResultOut(BaseModel):
    """Contract schema `QuizResult`."""

    score: float
    questions: list[QuizQuestionResultOut]
    topic_scores: list[TopicScoreOut]


class QuizSummaryOut(BaseModel):
    """Contract schema `QuizSummary`."""

    id: uuid.UUID
    course_id: uuid.UUID
    source_ids: list[uuid.UUID]
    difficulty_profile: DifficultyProfile = "balanced"
    assignment_id: uuid.UUID | None = None
    job: JobOut
    submitted: bool
    score: float | None
    due_at: datetime | None = None
    created_at: datetime


class QuizOut(QuizSummaryOut):
    """Contract schema `Quiz` (`result` omitted until submitted)."""

    questions: list[QuizQuestionOut]
    result: QuizResultOut | None = None


class QuizAnswerIn(BaseModel):
    question_id: uuid.UUID
    option_id: uuid.UUID


class QuizSubmissionIn(BaseModel):
    """Contract schema `QuizSubmission`."""

    answers: list[QuizAnswerIn]


def _location(passage: Passage) -> LocationOut:
    if passage.page is not None:
        return LocationOut(page=passage.page)
    if passage.slide is not None:
        return LocationOut(slide=passage.slide)
    if passage.heading is not None:
        return LocationOut(heading=passage.heading)
    return LocationOut()


def _compute_score(correct: int, total: int) -> Decimal:
    return (Decimal(correct * 100) / Decimal(total)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


async def _summaries_out(session: AsyncSession, quizzes: list[Quiz]) -> list[QuizSummaryOut]:
    if not quizzes:
        return []
    ids = [quiz.id for quiz in quizzes]
    links = await session.execute(
        select(QuizSource.quiz_id, QuizSource.source_id)
        .where(QuizSource.quiz_id.in_(ids))
        .order_by(QuizSource.source_id)
    )
    sources: dict[uuid.UUID, list[uuid.UUID]] = {quiz_id: [] for quiz_id in ids}
    for quiz_id, source_id in links:
        sources[quiz_id].append(source_id)
    jobs = {
        job.id: job
        for job in await session.scalars(
            select(Job).where(Job.id.in_([quiz.job_id for quiz in quizzes]))
        )
    }
    attempt_rows = await session.execute(
        select(QuizAttempt.quiz_id, QuizAttempt.assignment_id).where(QuizAttempt.quiz_id.in_(ids))
    )
    assignment_by_quiz: dict[uuid.UUID, uuid.UUID] = {
        quiz_id: assignment_id for quiz_id, assignment_id in attempt_rows
    }
    published_rows = await session.execute(
        select(QuizAssignment.source_quiz_id, QuizAssignment.id).where(
            QuizAssignment.source_quiz_id.in_(ids)
        )
    )
    for source_quiz_id, assignment_id in published_rows:
        assignment_by_quiz.setdefault(source_quiz_id, assignment_id)
    due_rows = await session.execute(
        select(QuizAssignment.id, QuizAssignment.due_at).where(
            QuizAssignment.id.in_(assignment_by_quiz.values())
        )
    )
    due_by_assignment = {assignment_id: due_at for assignment_id, due_at in due_rows}
    return [
        QuizSummaryOut(
            id=quiz.id,
            course_id=quiz.course_id,
            source_ids=sources[quiz.id],
            difficulty_profile=quiz.difficulty_profile,  # type: ignore[arg-type]
            assignment_id=assignment_by_quiz.get(quiz.id),
            job=JobOut.model_validate(jobs[quiz.job_id]),
            submitted=quiz.submitted_at is not None,
            score=float(quiz.score) if quiz.score is not None else None,
            due_at=due_by_assignment.get(assignment_by_quiz.get(quiz.id)),
            created_at=quiz.created_at,
        )
        for quiz in quizzes
    ]


async def _own_quiz(
    session: AsyncSession, quiz_id: uuid.UUID, user: User, *, for_update: bool = False
) -> Quiz:
    # Same 404 for another student's quiz so the API does not reveal existing IDs (access §6.1).
    stmt = select(Quiz).where(Quiz.id == quiz_id, Quiz.student_id == user.id)
    if for_update:
        stmt = stmt.with_for_update()
    quiz = await session.scalar(stmt)
    if quiz is None:
        raise ProblemError(404, "not_found", "Quiz bulunamadı.")
    return quiz


async def _load_questions_and_options(
    session: AsyncSession, quiz_id: uuid.UUID
) -> tuple[list[QuizQuestion], dict[uuid.UUID, list[QuizOption]], dict[uuid.UUID, TopicOut]]:
    questions = list(
        await session.scalars(
            select(QuizQuestion)
            .where(QuizQuestion.quiz_id == quiz_id)
            .order_by(QuizQuestion.position, QuizQuestion.id)
        )
    )
    if not questions:
        return [], {}, {}
    q_ids = [question.id for question in questions]
    options_rows = await session.scalars(
        select(QuizOption)
        .where(QuizOption.question_id.in_(q_ids))
        .order_by(QuizOption.question_id, QuizOption.position, QuizOption.id)
    )
    options_by_q: dict[uuid.UUID, list[QuizOption]] = {q_id: [] for q_id in q_ids}
    for option in options_rows:
        options_by_q[option.question_id].append(option)

    topic_ids = {question.topic_id for question in questions}
    topics_rows = await session.scalars(select(Topic).where(Topic.id.in_(topic_ids)))
    topics_by_id = {topic.id: TopicOut.model_validate(topic) for topic in topics_rows}
    return questions, options_by_q, topics_by_id


async def _build_result(
    session: AsyncSession,
    questions: list[QuizQuestion],
    options_by_q: dict[uuid.UUID, list[QuizOption]],
    topics_by_id: dict[uuid.UUID, TopicOut],
    selected_by_q: dict[uuid.UUID, uuid.UUID | None],
    saved_score: Decimal,
) -> QuizResultOut:
    passage_ids = [q.passage_id for q in questions if q.passage_id is not None]
    citations_by_passage: dict[uuid.UUID, CitationOut] = {}
    if passage_ids:
        rows = await session.execute(
            select(Passage, Source.file_name)
            .join(Source, Passage.source_id == Source.id)
            .where(Passage.id.in_(passage_ids))
        )
        for passage, file_name in rows:
            citations_by_passage[passage.id] = CitationOut(
                marker=1,
                passage_id=passage.id,
                source_id=passage.source_id,
                source_file_name=file_name,
                location=_location(passage),
            )

    topic_order_rows = await session.execute(
        select(Topic.id, Unit.position, Topic.position)
        .join(Unit, Topic.unit_id == Unit.id)
        .where(Topic.id.in_(topics_by_id.keys()))
    )
    topic_rank = {
        topic_id: (unit_pos, topic_pos, str(topic_id))
        for topic_id, unit_pos, topic_pos in topic_order_rows
    }

    question_results: list[QuizQuestionResultOut] = []
    topic_counts: dict[uuid.UUID, list[int]] = {}
    for question in questions:
        correct_opt = next(opt for opt in options_by_q[question.id] if opt.is_correct)
        selected_id = selected_by_q.get(question.id)
        is_correct = selected_id == correct_opt.id
        citation = (
            citations_by_passage.get(question.passage_id)
            if question.passage_id is not None
            else None
        )
        question_results.append(
            QuizQuestionResultOut(
                question_id=question.id,
                selected_option_id=selected_id,
                correct_option_id=correct_opt.id,
                is_correct=is_correct,
                citation=citation,
            )
        )
        counts = topic_counts.setdefault(question.topic_id, [0, 0])
        counts[1] += 1
        if is_correct:
            counts[0] += 1

    topic_scores = [
        TopicScoreOut(
            topic=topics_by_id[topic_id],
            correct=counts[0],
            total=counts[1],
        )
        for topic_id, counts in sorted(
            topic_counts.items(),
            key=lambda item: topic_rank.get(item[0], (0, 0, str(item[0]))),
        )
    ]
    return QuizResultOut(
        score=float(saved_score),
        questions=question_results,
        topic_scores=topic_scores,
    )


@router.get("/courses/{course_id}/quizzes", response_model=list[QuizSummaryOut])
async def list_quizzes(course: OwnCourse, user: Student, session: Session) -> list[QuizSummaryOut]:
    quizzes = await session.scalars(
        select(Quiz)
        .where(Quiz.student_id == user.id, Quiz.course_id == course.id)
        .order_by(Quiz.created_at.desc(), Quiz.id)
    )
    return await _summaries_out(session, list(quizzes))


@router.post("/courses/{course_id}/quizzes", response_model=QuizSummaryOut, status_code=202)
async def create_quiz(
    selection: SourceSelection,
    course: OwnCourse,
    user: Student,
    session: Session,
    gateway: Annotated[Gateway, Depends(get_gateway)],
) -> QuizSummaryOut:
    await session.commit()
    await check_token_limit(gateway, user)
    await lock_user(session, user)
    await check_selection(session, user, course.id, selection.source_ids)
    job = Job(user_id=user.id, type="quiz", status="waiting")
    session.add(job)
    await session.flush()
    quiz = Quiz(
        student_id=user.id,
        course_id=course.id,
        job_id=job.id,
        source_count=len(selection.source_ids),
    )
    session.add(quiz)
    await session.flush()
    session.add_all(
        QuizSource(quiz_id=quiz.id, source_id=source_id) for source_id in selection.source_ids
    )
    await session.commit()
    async with queue.connect() as redis:
        await queue.enqueue(redis, job.id)
    await session.refresh(quiz)
    return (await _summaries_out(session, [quiz]))[0]


@router.get(
    "/quizzes/{quiz_id}",
    response_model=QuizOut,
    response_model_exclude_unset=True,
)
async def get_quiz(quiz_id: uuid.UUID, user: Student, session: Session) -> QuizOut:
    quiz = await _own_quiz(session, quiz_id, user)
    summary = (await _summaries_out(session, [quiz]))[0]
    if summary.job.status != "done":
        return QuizOut(**summary.model_dump(), questions=[])

    questions, options_by_q, topics_by_id = await _load_questions_and_options(session, quiz.id)
    questions_out = [
        QuizQuestionOut(
            id=question.id,
            text=question.text,
            topic=topics_by_id[question.topic_id],
            difficulty=question.difficulty,  # type: ignore[arg-type]
            options=[QuizOptionOut.model_validate(opt) for opt in options_by_q[question.id]],
        )
        for question in questions
    ]
    if quiz.submitted_at is None:
        return QuizOut(**summary.model_dump(), questions=questions_out)

    answers = await session.scalars(
        select(QuizAnswer).where(QuizAnswer.question_id.in_([q.id for q in questions]))
    )
    selected_by_q = {answer.question_id: answer.option_id for answer in answers}
    saved_score = quiz.score if quiz.score is not None else Decimal("0.00")
    result = await _build_result(
        session, questions, options_by_q, topics_by_id, selected_by_q, saved_score
    )
    return QuizOut(**summary.model_dump(), questions=questions_out, result=result)


@router.post(
    "/quizzes/{quiz_id}/submission",
    response_model=QuizResultOut,
    response_model_exclude_unset=True,
)
async def submit_quiz(
    quiz_id: uuid.UUID,
    submission: QuizSubmissionIn,
    user: Student,
    session: Session,
) -> QuizResultOut:
    quiz = await _own_quiz(session, quiz_id, user, for_update=True)
    job_status = await session.scalar(select(Job.status).where(Job.id == quiz.job_id))
    if job_status != "done":
        raise ProblemError(409, "quiz_not_ready", "Quiz henüz hazır değil.")
    if quiz.submitted_at is not None:
        raise ProblemError(409, "quiz_already_submitted", "Bu quiz daha önce gönderildi.")

    questions, options_by_q, topics_by_id = await _load_questions_and_options(session, quiz.id)
    if not questions:
        raise ProblemError(409, "quiz_not_ready", "Quiz henüz hazır değil.")

    valid_options_by_q = {
        question.id: {option.id for option in options_by_q[question.id]} for question in questions
    }
    selected_by_q: dict[uuid.UUID, uuid.UUID | None] = {}
    for item in submission.answers:
        if item.question_id in selected_by_q:
            raise ProblemError(
                422, "validation_error", "Aynı soru için birden fazla cevap verildi."
            )
        valid_options = valid_options_by_q.get(item.question_id)
        if valid_options is None:
            raise ProblemError(422, "validation_error", "Soru bu quize ait değil.")
        if item.option_id not in valid_options:
            raise ProblemError(422, "validation_error", "Seçilen şık bu soruya ait değil.")
        selected_by_q[item.question_id] = item.option_id

    correct_count = 0
    for question in questions:
        selected_id = selected_by_q.get(question.id)
        correct_opt = next(opt for opt in options_by_q[question.id] if opt.is_correct)
        if selected_id == correct_opt.id:
            correct_count += 1
        session.add(QuizAnswer(question_id=question.id, option_id=selected_id))

    score = _compute_score(correct_count, len(questions))
    quiz.submitted_at = datetime.now(UTC)
    quiz.score = score
    await session.flush()

    result = await _build_result(
        session, questions, options_by_q, topics_by_id, selected_by_q, score
    )
    await session.commit()
    return result
