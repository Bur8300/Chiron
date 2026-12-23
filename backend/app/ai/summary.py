"""The summary job (WBS-5.3, FR-21, summary-quiz.md sections 1 to 3).

The worker runs `run_summary` for a `summary` job:

1. Load the passages of the selected sources (app.ai.generation). With topics, only the
   passages that are nearest to them (section 3.3).
2. Ask the model for the summary JSON through the gateway. One corrective request if the JSON
   is not valid and 35 seconds or more are left.
3. Fill the LaTeX template and compile it with Tectonic (app.ai.latex).
4. Store the PDF and save its key, only if this attempt still owns the job.

Each known failure is a `JobError` with the code and the Turkish message of section 1.2.
"""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select

from app.ai import gateway as ai_gateway
from app.ai.gateway import Answer, GatewayError, TokenLimitReached
from app.ai.gateway.core import JOB_MIN_LEFT
from app.ai.generation import load_passages, rank_by_topics
from app.ai.latex import (
    COMPILE_TIMEOUT,
    CompileFailed,
    CompileTimeout,
    InvalidSummary,
    NoTopicMatch,
    SummaryContent,
    compile_pdf,
    parse_summary,
    render_summary,
)
from app.ai.prompts.summary import correction_message, summary_messages
from app.ai.rag.errors import DeadlinePassed, SourceError
from app.db.models import (
    Course,
    Job,
    Source,
    StorageDeletion,
    Summary,
    SummarySource,
    SummaryTopic,
    Topic,
    Unit,
    User,
)
from app.db.session import session_factory
from app.services.deletion import record_files
from app.services.sources.access import usable_by
from app.services.storage import StorageError, get_storage
from app.worker.runner import HANDLERS, MESSAGES, JobError

# Section 3.2: the corrective request needs this much time left in the job.
CORRECTION_MIN_LEFT = 35.0
# The search for the topics. The rest of the time is for the model and the PDF.
TOPIC_SEARCH_SECONDS = 20.0
TIMEZONE = ZoneInfo("Europe/Istanbul")  # The date in the PDF header.

# Section 1.2. `timeout` and `internal_error` come from the runner.
ERRORS = {
    "invalid_ai_output": "Üretilen içerik doğrulanamadı. Lütfen tekrar deneyin.",
    "pdf_compile_failed": "Özet PDF dosyası oluşturulamadı. Lütfen tekrar deneyin.",
    "ai_unavailable": (
        "Yapay zeka servisi şu an yanıt vermiyor. Lütfen daha sonra tekrar deneyin."
    ),
    "token_limit_reached": "Yapay zekâ kullanım sınırına ulaştın.",  # Daily or monthly.
    "source_not_ready": "Seçtiğin kaynaklardan biri silindi ya da hazır değil.",
    "topics_not_found": (
        "Seçtiğin konular bu kaynaklarda bulunamadı. Başka bir konu veya kaynak seç."
    ),
}

log = logging.getLogger(__name__)


def _error(code: str) -> JobError:
    return JobError(code, ERRORS.get(code) or MESSAGES[code])


def _seconds_left(deadline: datetime) -> float:
    return (deadline - datetime.now(UTC)).total_seconds()


async def run_summary(job: Job, deadline: datetime | None) -> None:
    assert deadline is not None  # A summary job has the 2-minute limit (runner.TIME_LIMITED).
    async with session_factory()() as session:
        summary = await session.scalar(select(Summary).where(Summary.job_id == job.id))
        if summary is None:
            return  # The student deleted the account while the job waited.
        course = await session.get(Course, summary.course_id)
        owner_role = await session.scalar(select(User.role).where(User.id == job.user_id))
        sources = list(
            await session.scalars(
                select(Source)
                .join(SummarySource, SummarySource.source_id == Source.id)
                .where(
                    SummarySource.summary_id == summary.id,
                    Source.status == "ready",
                    usable_by(job.user_id),
                )
                .order_by(Source.created_at, Source.id)
            )
        )
        # A source was deleted, or the student lost the access to a shared source, after the job
        # started (summary-quiz.md 1.2, rule 2; sources.md 5.6).
        if len(sources) != summary.source_count:
            raise _error("source_not_ready")
        topics = list(
            await session.scalars(
                select(Topic.name)
                .join(SummaryTopic, SummaryTopic.topic_id == Topic.id)
                .join(Unit, Unit.id == Topic.unit_id)
                .where(SummaryTopic.summary_id == summary.id)
                .order_by(Unit.position, Topic.position)
            )
        )
    source_ids = [source.id for source in sources]
    ranked = await _search(source_ids, topics, deadline) if topics else None
    async with session_factory()() as session:
        passages = await load_passages(session, source_ids, ranked=ranked)
        # The student can delete a source or lose the access during the search.
        left = await session.scalars(
            select(Source.id).where(
                Source.id.in_(source_ids), Source.status == "ready", usable_by(job.user_id)
            )
        )
        if len(set(left)) != len(source_ids):
            raise _error("source_not_ready")
    if topics and not passages:
        raise _error("topics_not_found")
    by_index = {passage.index: passage for passage in passages}
    used = {passage.source_id for passage in passages}
    purpose = "teacher_summary" if owner_role == "teacher" else "summary"

    def parse(text: str) -> SummaryContent:
        try:
            return parse_summary(text, by_index)
        except NoTopicMatch as error:
            if topics:
                raise _error("topics_not_found") from error
            raise  # Without topics, it is an invalid answer.

    messages = summary_messages(
        course.name,
        passages,
        style=summary.style,
        topics=topics,
        custom_prompt=summary.custom_prompt,
    )
    answer = await _ask(job, purpose, course.id, messages, deadline)
    try:
        content = parse(answer.text)
    except InvalidSummary as error:
        if _seconds_left(deadline) < CORRECTION_MIN_LEFT:
            raise _error("invalid_ai_output") from error
        log.warning("Summary job %s: invalid answer, one corrective request.", job.id)
        messages += correction_message(answer.text, str(error)[:500])
        answer = await _ask(job, purpose, course.id, messages, deadline)
        try:
            content = parse(answer.text)
        except InvalidSummary as second:
            raise _error("invalid_ai_output") from second

    latex = render_summary(
        content,
        by_index,
        course=course.name,
        # With topics, a source can have no passage in the prompt. Then it is not a source.
        sources=[(s.id, s.file_name) for s in sources if s.id in used],
        day=datetime.now(TIMEZONE).date(),
    )
    try:
        pdf = await compile_pdf(latex, timeout=min(COMPILE_TIMEOUT, _seconds_left(deadline)))
    except CompileTimeout as error:
        raise _error("timeout") from error
    except CompileFailed as error:
        # The Tectonic output has text of the sources, so it does not go to the log.
        log.warning("Summary job %s: the PDF did not compile.", job.id)
        raise _error("pdf_compile_failed") from error
    await _save(job, summary.id, pdf)


async def _search(
    source_ids: list[uuid.UUID], topics: list[str], deadline: datetime
) -> list[list[uuid.UUID]]:
    seconds = min(TOPIC_SEARCH_SECONDS, _seconds_left(deadline))
    limit = datetime.now(UTC) + timedelta(seconds=seconds)
    try:
        # The time-out also covers the wait for a free request, when the worker embeds uploads.
        async with asyncio.timeout(seconds):
            return await rank_by_topics(source_ids, topics, limit)
    except (SourceError, DeadlinePassed, TimeoutError) as error:
        if _seconds_left(deadline) < JOB_MIN_LEFT:
            raise _error("timeout") from error
        raise _error("ai_unavailable") from error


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
            response_format={"type": "json_object"} if purpose == "teacher_summary" else None,
        )
    except TokenLimitReached as error:
        raise _error("token_limit_reached") from error
    except GatewayError as error:
        # The gateway makes no request with too little time left (gateway.md 4.2). The job is
        # then over its time, not without an AI service (section 1.1).
        if _seconds_left(deadline) < JOB_MIN_LEFT:
            raise _error("timeout") from error
        raise _error("ai_unavailable") from error


async def _save(job: Job, summary_id: uuid.UUID, pdf: bytes) -> None:
    """Store the PDF, then save its key if this attempt still owns the job.

    The storage_deletions row comes first, so a file without a summary is deleted by the
    cleanup (sources.md 4.4). The sweeper or a retry can take the job from a slow attempt.
    """
    key = f"summaries/{uuid.uuid4()}.pdf"  # No name or portal ID in the key (privacy).
    async with session_factory()() as session:
        await record_files(session, [key])
        await session.commit()
    try:
        await get_storage().write(key, pdf)
    except StorageError as error:
        log.error("Summary job %s: the PDF cannot be stored: %s", job.id, error)
        raise _error("internal_error") from error
    async with session_factory()() as session:
        # Lock order of deletion.py: the job first, then the summary.
        owner = await session.scalar(
            select(Job.id)
            .where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
            .with_for_update()
        )
        summary = await session.scalar(
            select(Summary).where(Summary.id == summary_id).with_for_update()
        )
        if owner is None or summary is None:
            await session.commit()
            return  # The file stays in storage_deletions, so the cleanup deletes it.
        if summary.pdf_storage_key:
            await record_files(session, [summary.pdf_storage_key])
        summary.pdf_storage_key = key
        await session.execute(delete(StorageDeletion).where(StorageDeletion.storage_key == key))
        await session.commit()


HANDLERS["summary"] = run_summary
