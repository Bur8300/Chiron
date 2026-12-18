"""Phase 2 LLM study-step generation and strict validation (study-planner.md §4)."""

import json
import logging
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Protocol

from app.ai.gateway.core import Answer
from app.ai.gateway.errors import GatewayError
from app.services.planner.rules import PlannedItem, PlannedStep

log = logging.getLogger(__name__)

AI_STEP_DEADLINE_SECONDS = 90
MAX_STEP_CHARS = 240
EXPECTED_KINDS = ("review_topic", "practice_questions")
_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)

SYSTEM_PROMPT = (
    "Sen Türkiye'deki lise öğrencileri için haftalık çalışma planı hazırlayan bir eğitim "
    "asistanısın. Sadece Türkçe yaz. Yanıtın yalnızca geçerli bir JSON nesnesi olsun; "
    "ek açıklama veya markdown ekleme. JSON anahtarları verilen her topic_id olmalı, "
    "her topic_id için tam olarak iki adım dönmeli: "
    '1) {"kind": "review_topic", "text": "..."} (konu tekrarı, en fazla 240 karakter) '
    '2) {"kind": "practice_questions", "text": "..."} '
    "(soru/kısa sınav çözümü, en fazla 240 karakter)."
)


class CompleteGateway(Protocol):
    async def complete(
        self,
        student_id: uuid.UUID,
        purpose: str,
        messages: list[dict],
        deadline: datetime,
        job_id: uuid.UUID | None,
    ) -> Answer: ...


def build_steps_messages(items: Sequence[PlannedItem]) -> list[dict[str, str]]:
    """Build privacy-safe prompt messages (NFR-04: no student name, portal ID, or classmates)."""
    payload_items = []
    for item in items:
        entry: dict[str, object] = {
            "topic_id": str(item.topic_id),
            "course_name": item.course_name,
            "topic_name": item.topic_name,
            "reason": item.reason,
            "success_rate": float(item.success_rate),
            "hours": item.hours,
        }
        if item.reason == "below_class_average" and item.class_average is not None:
            entry["class_average"] = float(item.class_average)
        payload_items.append(entry)

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps({"weak_topics": payload_items}, ensure_ascii=False),
        },
    ]


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def parse_ai_steps(
    raw_text: str, items: Sequence[PlannedItem]
) -> dict[uuid.UUID, list[PlannedStep]] | None:
    """Validate LLM JSON strictly; return None on any schema or content violation."""
    cleaned = raw_text.strip()
    fence = _FENCE_RE.match(cleaned)
    if fence:
        cleaned = fence.group(1).strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    result: dict[uuid.UUID, list[PlannedStep]] = {}
    for item in items:
        raw_steps = data.get(str(item.topic_id))
        if not isinstance(raw_steps, list) or len(raw_steps) != 2:
            return None
        validated: list[PlannedStep] = []
        for idx, expected_kind in enumerate(EXPECTED_KINDS):
            step = raw_steps[idx]
            if not isinstance(step, dict) or step.get("kind") != expected_kind:
                return None
            text = step.get("text")
            if not isinstance(text, str):
                return None
            normalized = text.strip()
            if not normalized or len(normalized) > MAX_STEP_CHARS or _has_control_chars(normalized):
                return None
            validated.append(PlannedStep(position=idx + 1, kind=expected_kind, text=normalized))
        result[item.topic_id] = validated
    return result


async def generate_ai_steps(
    gateway: CompleteGateway,
    student_id: uuid.UUID,
    items: Sequence[PlannedItem],
    *,
    job_id: uuid.UUID | None,
    now: datetime | None = None,
) -> dict[uuid.UUID, list[PlannedStep]] | None:
    """Call LLM gateway once per student; return None on quota, outage, or invalid output."""
    if not items:
        return None
    messages = build_steps_messages(items)
    deadline = (now or datetime.now(UTC)) + timedelta(seconds=AI_STEP_DEADLINE_SECONDS)
    try:
        answer = await gateway.complete(student_id, "study_plan", messages, deadline, job_id)
    except (GatewayError, TimeoutError) as exc:
        log.info("Study plan AI steps fell back to defaults for %s: %s", student_id, exc)
        return None
    return parse_ai_steps(answer.text, items)
