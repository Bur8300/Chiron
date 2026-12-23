"""Teacher mentor quiz and summary endpoints (WBS-5.4 / #185).

Implements:
- POST   /api/v1/teacher/courses/{course_id}/quizzes
- GET    /api/v1/teacher/quizzes/{quiz_id}
- DELETE /api/v1/teacher/quizzes/{quiz_id}/questions/{question_id}
- POST   /api/v1/teacher/quizzes/{quiz_id}/publish
- GET    /api/v1/teacher/quiz-assignments
- GET    /api/v1/teacher/quiz-assignments/{assignment_id}/results
- GET    /api/v1/teacher/courses/{course_id}/summaries
- POST   /api/v1/teacher/courses/{course_id}/summaries
- GET    /api/v1/teacher/summaries/{summary_id}/pdf

Enforces FR-07 (teacher subject & StudentTeacher scoping), keeps student self-study quizzes
isolated from teacher assignment results, and bills teacher-generated AI calls to the teacher.
"""

import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import Gateway, get_gateway
from app.ai.prompts.quiz import (
    MAX_QUESTIONS,
    MIN_QUESTIONS,
    DifficultyProfile,
    QuestionDifficulty,
)
from app.ai.quiz import QUIZ_COUNT_KEY_PREFIX, QUIZ_COUNT_TTL_SECONDS
from app.api.dashboard import StudentRef
from app.api.deps import Session, require_role
from app.api.problems import ProblemError, check_token_limit
from app.api.quizzes import (
    CitationOut,
    QuizSummaryOut,
    TopicOut,
    _load_questions_and_options,
    _location,
    _summaries_out,
)
from app.api.summaries import (
    Style,
    SummaryOut,
    check_selection,
    lock_user,
    summaries_out,
)
from app.db.models import (
    Course,
    Job,
    Passage,
    Quiz,
    QuizAnswer,
    QuizAssignment,
    QuizAttempt,
    QuizOption,
    QuizQuestion,
    QuizSource,
    SchoolClass,
    Source,
    StudentTeacher,
    Summary,
    SummaryShare,
    SummarySource,
    SummaryTopic,
    TeachingAssignment,
    Topic,
    Unit,
    User,
)
from app.services.storage import StorageError, get_storage
from app.worker import queue

router = APIRouter(prefix="/api/v1/teacher", tags=["teacher"])
log = logging.getLogger(__name__)

Teacher = Annotated[User, Depends(require_role("teacher"))]


# ---------------------------------------------------------------- schemas


def _ensure_unique(values: list[uuid.UUID], label: str) -> list[uuid.UUID]:
    if len(set(values)) != len(values):
        raise ValueError(f"{label} must contain unique items")
    return values


class CreateTeacherQuizRequest(BaseModel):
    """Contract schema `CreateTeacherQuizRequest`."""

    source_ids: list[uuid.UUID] = Field(min_length=1)
    difficulty_profile: DifficultyProfile = "balanced"
    question_count: int = Field(default=MAX_QUESTIONS, ge=MIN_QUESTIONS, le=MAX_QUESTIONS)

    @field_validator("source_ids")
    @classmethod
    def _unique_sources(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        return _ensure_unique(value, "source_ids")


class TeacherQuizOptionOut(BaseModel):
    """Contract schema `TeacherQuizOption`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str
    is_correct: bool


class TeacherQuizQuestionOut(BaseModel):
    """Contract schema `TeacherQuizQuestion`."""

    id: uuid.UUID
    text: str
    topic: TopicOut
    difficulty: QuestionDifficulty | None = None
    options: list[TeacherQuizOptionOut]
    citation: CitationOut | None


class TeacherQuizDraftOut(QuizSummaryOut):
    """Contract schema `TeacherQuizDraft`."""

    questions: list[TeacherQuizQuestionOut]


class PublishTeacherQuizRequest(BaseModel):
    """Contract schema `PublishTeacherQuizRequest`."""

    title: str | None = Field(default=None, max_length=200)
    class_id: uuid.UUID | None = None
    student_ids: list[uuid.UUID] | None = Field(default=None, min_length=1)
    due_at: datetime | None = None

    @field_validator("student_ids")
    @classmethod
    def _unique_students(cls, value: list[uuid.UUID] | None) -> list[uuid.UUID] | None:
        if value is not None:
            return _ensure_unique(value, "student_ids")
        return value

    @model_validator(mode="after")
    def _one_target(self) -> "PublishTeacherQuizRequest":
        if (self.class_id is not None) == (self.student_ids is not None):
            raise ValueError("Provide exactly one of class_id or student_ids")
        return self


class QuizAssignmentSummaryOut(BaseModel):
    """Contract schema `QuizAssignmentSummary`."""

    id: uuid.UUID
    quiz_id: uuid.UUID
    course_id: uuid.UUID
    title: str | None = None
    class_id: uuid.UUID | None = None
    student_ids: list[uuid.UUID]
    due_at: datetime | None = None
    published_at: datetime


class QuizAssignmentAttemptOut(BaseModel):
    """One student attempt inside contract schema `QuizAssignmentResults`."""

    student: StudentRef
    submitted: bool
    score: float | None = Field(default=None, ge=0, le=100)
    submitted_at: datetime | None = None


class QuizAssignmentTopicResultOut(BaseModel):
    """Per-topic breakdown inside contract schema `QuizAssignmentResults` (FR-44)."""

    topic: TopicOut
    correct: int = Field(ge=0)
    total: int = Field(ge=0)
    accuracy: float | None = Field(default=None, ge=0, le=100)


class QuizAssignmentQuestionResultOut(BaseModel):
    """Per-question breakdown inside contract schema `QuizAssignmentResults` (FR-44)."""

    position: int = Field(ge=1)
    text: str
    topic: TopicOut
    difficulty: QuestionDifficulty | None = None
    correct: int = Field(ge=0)
    total: int = Field(ge=0)
    accuracy: float | None = Field(default=None, ge=0, le=100)


class QuizAssignmentResultsOut(BaseModel):
    """Contract schema `QuizAssignmentResults`."""

    assignment: QuizAssignmentSummaryOut
    attempts: list[QuizAssignmentAttemptOut]
    topic_results: list[QuizAssignmentTopicResultOut] = Field(default_factory=list)
    question_results: list[QuizAssignmentQuestionResultOut] = Field(default_factory=list)


class CreateTeacherSummaryRequest(BaseModel):
    """Contract schema `CreateTeacherSummaryRequest`."""

    source_ids: list[uuid.UUID] = Field(min_length=1)
    topic_ids: list[uuid.UUID] | None = None
    style: Style = "detailed"
    custom_prompt: str | None = Field(default=None, max_length=800)
    class_id: uuid.UUID | None = None
    student_ids: list[uuid.UUID] | None = Field(default=None, min_length=1)

    @field_validator("custom_prompt")
    @classmethod
    def _plain_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value.encode()
        if "\x00" in value:
            raise ValueError("custom_prompt has a NUL character")
        return value.strip() or None

    @field_validator("source_ids")
    @classmethod
    def _unique_sources(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        return _ensure_unique(value, "source_ids")

    @field_validator("topic_ids")
    @classmethod
    def _unique_topics(cls, value: list[uuid.UUID] | None) -> list[uuid.UUID] | None:
        if value is not None:
            return _ensure_unique(value, "topic_ids")
        return value

    @field_validator("student_ids")
    @classmethod
    def _unique_students(cls, value: list[uuid.UUID] | None) -> list[uuid.UUID] | None:
        if value is not None:
            return _ensure_unique(value, "student_ids")
        return value

    @model_validator(mode="after")
    def _one_target(self) -> "CreateTeacherSummaryRequest":
        if (self.class_id is not None) == (self.student_ids is not None):
            raise ValueError("Provide exactly one of class_id or student_ids")
        return self


# ---------------------------------------------------------------- access helpers


async def _teacher_course(session: AsyncSession, teacher: User, course_id: uuid.UUID) -> Course:
    """Verify the course exists, matches the teacher's subject, and is assigned to the teacher."""
    course = await session.get(Course, course_id)
    if course is None:
        raise ProblemError(404, "not_found", "Ders bulunamadı.")
    if course.subject_id != teacher.subject_id:
        raise ProblemError(
            403, "forbidden", "Yalnızca kendi branşındaki derslerde işlem yapabilirsin."
        )
    has_student_link = await session.scalar(
        select(StudentTeacher.student_id)
        .where(StudentTeacher.teacher_id == teacher.id, StudentTeacher.course_id == course.id)
        .limit(1)
    )
    has_class_link = (
        has_student_link is not None
        or await session.scalar(
            select(TeachingAssignment.class_id)
            .where(
                TeachingAssignment.teacher_id == teacher.id,
                TeachingAssignment.course_id == course.id,
            )
            .limit(1)
        )
        is not None
    )
    if not has_class_link:
        raise ProblemError(403, "forbidden", "Bu derse atanmış değilsin.")
    return course


async def _own_teacher_quiz(
    session: AsyncSession, quiz_id: uuid.UUID, teacher: User, *, for_update: bool = False
) -> Quiz:
    stmt = select(Quiz).where(Quiz.id == quiz_id, Quiz.student_id == teacher.id)
    if for_update:
        stmt = stmt.with_for_update()
    quiz = await session.scalar(stmt)
    if quiz is None:
        raise ProblemError(404, "not_found", "Quiz bulunamadı.")
    return quiz


async def _resolve_target_students(
    session: AsyncSession,
    teacher: User,
    course_id: uuid.UUID,
    *,
    class_id: uuid.UUID | None,
    student_ids: list[uuid.UUID] | None,
) -> list[uuid.UUID]:
    """Resolve and verify FR-07 assigned target students for a class or explicit student list."""
    assigned_stmt = (
        select(User.id)
        .join(StudentTeacher, StudentTeacher.student_id == User.id)
        .where(
            User.role == "student",
            StudentTeacher.teacher_id == teacher.id,
            StudentTeacher.course_id == course_id,
        )
    )
    if class_id is not None:
        school_class = await session.get(SchoolClass, class_id)
        if school_class is None:
            raise ProblemError(404, "not_found", "Sınıf bulunamadı.")
        target_ids = sorted(
            set(await session.scalars(assigned_stmt.where(User.class_id == class_id))),
            key=str,
        )
        if not target_ids:
            raise ProblemError(
                403, "forbidden", "Bu sınıfta bu ders için sana atanmış öğrenci bulunamadı."
            )
        return target_ids

    assert student_ids is not None
    assigned_ids = set(await session.scalars(assigned_stmt.where(User.id.in_(student_ids))))
    if len(assigned_ids) != len(student_ids):
        raise ProblemError(403, "forbidden", "Seçilen öğrencilerden biri bu derste sana atanmamış.")
    return sorted(assigned_ids, key=str)


async def _citations_by_passage(
    session: AsyncSession, questions: list[QuizQuestion]
) -> dict[uuid.UUID, CitationOut]:
    passage_ids = [q.passage_id for q in questions if q.passage_id is not None]
    if not passage_ids:
        return {}
    rows = await session.execute(
        select(Passage, Source.file_name)
        .join(Source, Passage.source_id == Source.id)
        .where(Passage.id.in_(passage_ids))
    )
    return {
        passage.id: CitationOut(
            marker=1,
            passage_id=passage.id,
            source_id=passage.source_id,
            source_file_name=file_name,
            location=_location(passage),
        )
        for passage, file_name in rows
    }


def _assignment_summary(
    assignment: QuizAssignment, student_ids: list[uuid.UUID]
) -> QuizAssignmentSummaryOut:
    assert assignment.published_at is not None
    return QuizAssignmentSummaryOut(
        id=assignment.id,
        quiz_id=assignment.source_quiz_id,
        course_id=assignment.course_id,
        title=assignment.title,
        class_id=assignment.class_id,
        student_ids=student_ids,
        due_at=assignment.due_at,
        published_at=assignment.published_at,
    )


# ---------------------------------------------------------------- teacher quizzes


@router.post("/courses/{course_id}/quizzes", response_model=QuizSummaryOut, status_code=202)
async def create_teacher_quiz(
    course_id: uuid.UUID,
    request: CreateTeacherQuizRequest,
    teacher: Teacher,
    session: Session,
    gateway: Annotated[Gateway, Depends(get_gateway)],
) -> QuizSummaryOut:
    course = await _teacher_course(session, teacher, course_id)
    await session.commit()
    await check_token_limit(gateway, teacher)
    await lock_user(session, teacher)
    await check_selection(session, teacher, course.id, request.source_ids)

    job = Job(user_id=teacher.id, type="quiz", status="waiting")
    session.add(job)
    await session.flush()
    quiz = Quiz(
        student_id=teacher.id,
        course_id=course.id,
        job_id=job.id,
        source_count=len(request.source_ids),
        difficulty_profile=request.difficulty_profile,
    )
    session.add(quiz)
    await session.flush()
    session.add_all(
        QuizSource(quiz_id=quiz.id, source_id=source_id) for source_id in request.source_ids
    )
    await session.commit()

    async with queue.connect() as redis:
        try:
            await redis.set(
                f"{QUIZ_COUNT_KEY_PREFIX}{quiz.id}",
                str(request.question_count),
                ex=QUIZ_COUNT_TTL_SECONDS,
            )
        except RedisError:
            log.warning("Could not store question_count hint for quiz %s.", quiz.id)
        await queue.enqueue(redis, job.id)

    await session.refresh(quiz)
    return (await _summaries_out(session, [quiz]))[0]


@router.get(
    "/quizzes/{quiz_id}",
    response_model=TeacherQuizDraftOut,
    response_model_exclude_unset=True,
)
async def get_teacher_quiz(
    quiz_id: uuid.UUID, teacher: Teacher, session: Session
) -> TeacherQuizDraftOut:
    quiz = await _own_teacher_quiz(session, quiz_id, teacher)
    summary = (await _summaries_out(session, [quiz]))[0]
    if summary.job.status != "done":
        return TeacherQuizDraftOut(**summary.model_dump(), questions=[])

    questions, options_by_q, topics_by_id = await _load_questions_and_options(session, quiz.id)
    citations = await _citations_by_passage(session, questions)
    questions_out = [
        TeacherQuizQuestionOut(
            id=question.id,
            text=question.text,
            topic=topics_by_id[question.topic_id],
            difficulty=question.difficulty,  # type: ignore[arg-type]
            options=[TeacherQuizOptionOut.model_validate(opt) for opt in options_by_q[question.id]],
            citation=(
                citations.get(question.passage_id) if question.passage_id is not None else None
            ),
        )
        for question in questions
    ]
    return TeacherQuizDraftOut(**summary.model_dump(), questions=questions_out)


@router.delete("/quizzes/{quiz_id}/questions/{question_id}", status_code=204)
async def remove_teacher_quiz_question(
    quiz_id: uuid.UUID,
    question_id: uuid.UUID,
    teacher: Teacher,
    session: Session,
) -> Response:
    quiz = await _own_teacher_quiz(session, quiz_id, teacher, for_update=True)
    job_status = await session.scalar(select(Job.status).where(Job.id == quiz.job_id))
    if job_status != "done":
        raise ProblemError(409, "quiz_not_editable", "Quiz henüz düzenlenebilir durumda değil.")
    already_published = await session.scalar(
        select(QuizAssignment.id).where(QuizAssignment.source_quiz_id == quiz.id)
    )
    if already_published is not None:
        raise ProblemError(409, "quiz_not_editable", "Yayınlanmış bir quizden soru silinemez.")

    questions = list(
        await session.scalars(
            select(QuizQuestion)
            .where(QuizQuestion.quiz_id == quiz.id)
            .order_by(QuizQuestion.position, QuizQuestion.id)
        )
    )
    target = next((q for q in questions if q.id == question_id), None)
    if target is None:
        raise ProblemError(404, "not_found", "Soru bulunamadı.")
    if len(questions) <= MIN_QUESTIONS:
        raise ProblemError(409, "quiz_not_editable", "Quizde en az 5 soru kalmalıdır.")

    remaining = [q for q in questions if q.id != question_id]
    await session.delete(target)
    await session.flush()

    # Shift remaining positions to a temporary offset before renumbering 1..N so the unique
    # (quiz_id, position) constraint never collides during bulk updates.
    offset = len(questions) + 100
    await session.execute(
        update(QuizQuestion)
        .where(QuizQuestion.quiz_id == quiz.id)
        .values(position=QuizQuestion.position + offset)
    )
    await session.flush()
    for pos, question in enumerate(remaining, start=1):
        question.position = pos
    await session.commit()
    return Response(status_code=204)


@router.post(
    "/quizzes/{quiz_id}/publish",
    response_model=QuizAssignmentSummaryOut,
    status_code=201,
)
async def publish_teacher_quiz(
    quiz_id: uuid.UUID,
    request: PublishTeacherQuizRequest,
    teacher: Teacher,
    session: Session,
) -> QuizAssignmentSummaryOut:
    quiz = await _own_teacher_quiz(session, quiz_id, teacher, for_update=True)
    await _teacher_course(session, teacher, quiz.course_id)

    job_status = await session.scalar(select(Job.status).where(Job.id == quiz.job_id))
    if job_status != "done":
        raise ProblemError(409, "quiz_not_ready", "Quiz henüz hazır değil.")
    existing = await session.scalar(
        select(QuizAssignment.id).where(QuizAssignment.source_quiz_id == quiz.id)
    )
    if existing is not None:
        raise ProblemError(409, "quiz_not_ready", "Bu quiz zaten yayınlandı.")

    questions, options_by_q, _ = await _load_questions_and_options(session, quiz.id)
    if len(questions) < MIN_QUESTIONS:
        raise ProblemError(409, "quiz_not_ready", "Quizde yayınlamak için yeterli soru yok.")

    target_student_ids = await _resolve_target_students(
        session,
        teacher,
        quiz.course_id,
        class_id=request.class_id,
        student_ids=request.student_ids,
    )
    draft_source_ids = list(
        await session.scalars(
            select(QuizSource.source_id)
            .where(QuizSource.quiz_id == quiz.id)
            .order_by(QuizSource.source_id)
        )
    )

    now = datetime.now(UTC)
    clean_title = request.title.strip() if request.title and request.title.strip() else None
    assignment = QuizAssignment(
        teacher_id=teacher.id,
        course_id=quiz.course_id,
        class_id=request.class_id,
        source_quiz_id=quiz.id,
        title=clean_title,
        due_at=request.due_at,
        published_at=now,
    )
    session.add(assignment)
    await session.flush()

    for student_id in target_student_ids:
        student_job = Job(
            user_id=student_id,
            type="quiz",
            status="done",
            started_at=now,
            finished_at=now,
        )
        session.add(student_job)
        await session.flush()
        student_quiz = Quiz(
            student_id=student_id,
            course_id=quiz.course_id,
            job_id=student_job.id,
            source_count=max(1, len(draft_source_ids) or quiz.source_count),
            difficulty_profile=quiz.difficulty_profile,
        )
        session.add(student_quiz)
        await session.flush()
        if draft_source_ids:
            session.add_all(
                QuizSource(quiz_id=student_quiz.id, source_id=source_id)
                for source_id in draft_source_ids
            )
        for q_pos, draft_q in enumerate(questions, start=1):
            cloned_q = QuizQuestion(
                quiz_id=student_quiz.id,
                position=q_pos,
                text=draft_q.text,
                topic_id=draft_q.topic_id,
                passage_id=draft_q.passage_id,
                difficulty=draft_q.difficulty,
            )
            session.add(cloned_q)
            await session.flush()
            session.add_all(
                QuizOption(
                    question_id=cloned_q.id,
                    position=o_pos,
                    text=opt.text,
                    is_correct=opt.is_correct,
                )
                for o_pos, opt in enumerate(options_by_q[draft_q.id], start=1)
            )
        session.add(
            QuizAttempt(
                assignment_id=assignment.id,
                student_id=student_id,
                quiz_id=student_quiz.id,
            )
        )

    await session.commit()
    return _assignment_summary(assignment, target_student_ids)


@router.get("/quiz-assignments", response_model=list[QuizAssignmentSummaryOut])
async def list_teacher_quiz_assignments(
    teacher: Teacher, session: Session
) -> list[QuizAssignmentSummaryOut]:
    assignments = list(
        await session.scalars(
            select(QuizAssignment)
            .where(QuizAssignment.teacher_id == teacher.id)
            .order_by(
                QuizAssignment.published_at.desc(),
                QuizAssignment.created_at.desc(),
                QuizAssignment.id,
            )
        )
    )
    if not assignments:
        return []
    ids = [assignment.id for assignment in assignments]
    rows = await session.execute(
        select(QuizAttempt.assignment_id, QuizAttempt.student_id)
        .join(QuizAssignment, QuizAssignment.id == QuizAttempt.assignment_id)
        .join(
            StudentTeacher,
            (StudentTeacher.teacher_id == teacher.id)
            & (StudentTeacher.student_id == QuizAttempt.student_id)
            & (StudentTeacher.course_id == QuizAssignment.course_id),
        )
        .where(QuizAttempt.assignment_id.in_(ids))
        .order_by(QuizAttempt.student_id)
    )
    students_by_assignment: dict[uuid.UUID, list[uuid.UUID]] = {aid: [] for aid in ids}
    for assignment_id, student_id in rows:
        students_by_assignment[assignment_id].append(student_id)
    return [
        _assignment_summary(assignment, sorted(students_by_assignment[assignment.id], key=str))
        for assignment in assignments
    ]


@router.get("/quiz-assignments/{assignment_id}/results", response_model=QuizAssignmentResultsOut)
async def get_teacher_quiz_assignment_results(
    assignment_id: uuid.UUID,
    teacher: Teacher,
    session: Session,
) -> QuizAssignmentResultsOut:
    assignment = await session.scalar(
        select(QuizAssignment).where(
            QuizAssignment.id == assignment_id,
            QuizAssignment.teacher_id == teacher.id,
        )
    )
    if assignment is None:
        raise ProblemError(404, "not_found", "Quiz ataması bulunamadı.")

    rows = list(
        await session.execute(
            select(User, SchoolClass.name, Quiz)
            .join(QuizAttempt, QuizAttempt.student_id == User.id)
            .join(
                StudentTeacher,
                (StudentTeacher.teacher_id == teacher.id)
                & (StudentTeacher.student_id == QuizAttempt.student_id)
                & (StudentTeacher.course_id == assignment.course_id),
            )
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .outerjoin(SchoolClass, SchoolClass.id == User.class_id)
            .where(QuizAttempt.assignment_id == assignment.id)
            .order_by(User.first_name, User.last_name, User.id)
        )
    )
    student_ids = sorted([student.id for student, _, _ in rows], key=str)
    attempts = [
        QuizAssignmentAttemptOut(
            student=StudentRef(
                id=student.id,
                full_name=f"{student.first_name} {student.last_name}",
                class_name=class_name or "",
            ),
            submitted=student_quiz.submitted_at is not None,
            score=float(student_quiz.score) if student_quiz.score is not None else None,
            submitted_at=student_quiz.submitted_at,
        )
        for student, class_name, student_quiz in rows
    ]
    submitted_quiz_ids = [
        student_quiz.id for _, _, student_quiz in rows if student_quiz.submitted_at is not None
    ]
    template_rows = list(
        await session.execute(
            select(QuizQuestion, Topic)
            .join(Topic, Topic.id == QuizQuestion.topic_id)
            .where(QuizQuestion.quiz_id == assignment.source_quiz_id)
            .order_by(QuizQuestion.position, QuizQuestion.id)
        )
    )
    q_counts: dict[int, list[int]] = {}
    t_counts: dict[uuid.UUID, list[int]] = {}
    topics_by_id: dict[uuid.UUID, Topic] = {}
    topic_order: list[uuid.UUID] = []
    for template_q, topic in template_rows:
        q_counts[template_q.position] = [0, 0]
        if topic.id not in topics_by_id:
            topics_by_id[topic.id] = topic
            topic_order.append(topic.id)
            t_counts[topic.id] = [0, 0]

    if submitted_quiz_ids:
        answer_rows = await session.execute(
            select(QuizQuestion.position, QuizQuestion.topic_id, QuizOption.is_correct, Topic)
            .join(Topic, Topic.id == QuizQuestion.topic_id)
            .outerjoin(QuizAnswer, QuizAnswer.question_id == QuizQuestion.id)
            .outerjoin(QuizOption, QuizOption.id == QuizAnswer.option_id)
            .where(QuizQuestion.quiz_id.in_(submitted_quiz_ids))
        )
        for pos, topic_id, is_correct, topic in answer_rows:
            hit = 1 if is_correct is True else 0
            if pos in q_counts:
                q_counts[pos][0] += hit
                q_counts[pos][1] += 1
            if topic_id not in topics_by_id:
                topics_by_id[topic_id] = topic
                topic_order.append(topic_id)
                t_counts[topic_id] = [0, 0]
            t_counts[topic_id][0] += hit
            t_counts[topic_id][1] += 1

    topic_results = [
        QuizAssignmentTopicResultOut(
            topic=TopicOut(id=tid, name=topics_by_id[tid].name),
            correct=t_counts[tid][0],
            total=t_counts[tid][1],
            accuracy=round((t_counts[tid][0] / t_counts[tid][1]) * 100, 2)
            if t_counts[tid][1]
            else None,
        )
        for tid in topic_order
    ]
    question_results = [
        QuizAssignmentQuestionResultOut(
            position=template_q.position,
            text=template_q.text,
            topic=TopicOut(id=topic.id, name=topic.name),
            difficulty=template_q.difficulty,  # type: ignore[arg-type]
            correct=q_counts[template_q.position][0],
            total=q_counts[template_q.position][1],
            accuracy=round(
                (q_counts[template_q.position][0] / q_counts[template_q.position][1]) * 100, 2
            )
            if q_counts[template_q.position][1]
            else None,
        )
        for template_q, topic in template_rows
    ]

    return QuizAssignmentResultsOut(
        assignment=_assignment_summary(assignment, student_ids),
        attempts=attempts,
        topic_results=topic_results,
        question_results=question_results,
    )


# ---------------------------------------------------------------- teacher summaries


@router.get("/courses/{course_id}/summaries", response_model=list[SummaryOut])
async def list_teacher_summaries(
    course_id: uuid.UUID, teacher: Teacher, session: Session
) -> list[SummaryOut]:
    course = await _teacher_course(session, teacher, course_id)
    summaries = list(
        await session.scalars(
            select(Summary)
            .where(Summary.student_id == teacher.id, Summary.course_id == course.id)
            .order_by(Summary.created_at.desc(), Summary.id)
        )
    )
    return await summaries_out(session, summaries)


@router.post("/courses/{course_id}/summaries", response_model=SummaryOut, status_code=202)
async def create_teacher_summary(
    course_id: uuid.UUID,
    request: CreateTeacherSummaryRequest,
    teacher: Teacher,
    session: Session,
    gateway: Annotated[Gateway, Depends(get_gateway)],
) -> SummaryOut:
    course = await _teacher_course(session, teacher, course_id)
    if request.topic_ids:
        valid_topics = set(
            await session.scalars(
                select(Topic.id)
                .join(Unit, Topic.unit_id == Unit.id)
                .where(Unit.course_id == course.id, Topic.id.in_(request.topic_ids))
            )
        )
        if len(valid_topics) != len(request.topic_ids):
            raise ProblemError(
                422, "validation_error", "Seçilen konulardan biri bu derse ait değil."
            )

    target_student_ids = await _resolve_target_students(
        session,
        teacher,
        course.id,
        class_id=request.class_id,
        student_ids=request.student_ids,
    )

    await session.commit()
    await check_token_limit(gateway, teacher)
    await lock_user(session, teacher)
    await check_selection(session, teacher, course.id, request.source_ids)

    job = Job(user_id=teacher.id, type="summary", status="waiting")
    session.add(job)
    await session.flush()
    summary = Summary(
        student_id=teacher.id,
        course_id=course.id,
        job_id=job.id,
        source_count=len(request.source_ids),
        style=request.style,
        custom_prompt=request.custom_prompt,
    )
    session.add(summary)
    await session.flush()
    session.add_all(
        SummarySource(summary_id=summary.id, source_id=source_id)
        for source_id in request.source_ids
    )
    if request.topic_ids:
        session.add_all(
            SummaryTopic(summary_id=summary.id, topic_id=topic_id) for topic_id in request.topic_ids
        )
    session.add_all(
        SummaryShare(summary_id=summary.id, student_id=student_id, shared_by=teacher.id)
        for student_id in target_student_ids
    )
    await session.commit()
    async with queue.connect() as redis:
        await queue.enqueue(redis, job.id)
    await session.refresh(summary)
    return (await summaries_out(session, [summary]))[0]


@router.get(
    "/summaries/{summary_id}/pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def download_teacher_summary_pdf(
    summary_id: uuid.UUID, teacher: Teacher, session: Session
) -> Response:
    summary = await session.scalar(
        select(Summary).where(Summary.id == summary_id, Summary.student_id == teacher.id)
    )
    if summary is None:
        raise ProblemError(404, "not_found", "Özet bulunamadı.")
    status = await session.scalar(select(Job.status).where(Job.id == summary.job_id))
    if status != "done" or not summary.pdf_storage_key:
        raise ProblemError(409, "summary_not_ready", "Özet henüz hazır değil.")
    key = summary.pdf_storage_key
    await session.commit()
    try:
        pdf = await get_storage().read(key)
    except StorageError as error:
        log.error("Teacher summary %s PDF read failed: %s", summary_id, error)
        raise ProblemError(
            503, "storage_unavailable", "Dosya şu anda okunamıyor. Lütfen tekrar dene."
        ) from error
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="ozet.pdf"'},
    )
