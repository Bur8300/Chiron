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
from app.services.planner.rules import PlanMode, PlannedItem, PlannedStep

log = logging.getLogger(__name__)

AI_STEP_DEADLINE_SECONDS = 90
MAX_STEP_CHARS = 240
EXPECTED_KINDS = ("review_topic", "practice_questions")
_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)
_TURKISH_CHARS = frozenset("çğıİöşüÇĞÖŞÜ")
_WORD_RE = re.compile(r"[A-Za-zçğıİöşüÇĞÖŞÜ]+")
_NON_LATIN_RE = re.compile(
    r"[^\x20-\x7eçğıİöşüÇĞÖŞÜâîûÂÎÛ’‘“”–—•…°€₺′″"
    r"Α-Ωα-ω²³¹⁰⁴-⁹ⁿ⁻⁺₀-₉√±×÷·≤≥≠≈∞→←⇌∈⊆∩∪∑∫∆]"
)
_LATEX_RE = re.compile(r"[\\$]")
_ENGLISH_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "your",
        "this",
        "that",
        "about",
        "into",
        "read",
        "solve",
        "review",
        "practice",
        "study",
        "complete",
        "check",
        "focus",
        "answer",
        "make",
        "take",
        "write",
        "revise",
        "watch",
        "learn",
        "prepare",
        "textbook",
        "notes",
        "chapter",
        "summary",
        "quiz",
        "questions",
        "question",
        "topic",
        "topics",
        "exercises",
        "exercise",
        "problems",
        "lesson",
        "book",
        "page",
        "pages",
        "section",
        "ten",
        "five",
        "short",
        "weak",
        "course",
    }
)
_TURKISH_WORDS = frozenset(
    {
        "konu",
        "konuyu",
        "konusu",
        "konusunu",
        "konusunun",
        "konular",
        "tekrar",
        "soru",
        "sorular",
        "soruları",
        "sorularını",
        "sorusunu",
        "çöz",
        "coz",
        "not",
        "notları",
        "notlarını",
        "notlarini",
        "özet",
        "ozet",
        "özeti",
        "özetini",
        "ozetini",
        "sınav",
        "sinav",
        "kısa",
        "kisa",
        "test",
        "testi",
        "çalış",
        "calis",
        "oku",
        "incele",
        "pekiştir",
        "pekistir",
        "örnek",
        "ornek",
        "örnekleri",
        "ornekleri",
        "bölüm",
        "bolum",
        "ders",
        "kaynak",
        "kaynaklarından",
        "kaynaklarindan",
        "alıştırma",
        "alistirma",
        "ve",
        "ile",
        "için",
        "icin",
        "et",
        "yap",
        "bak",
        "hazırla",
        "hazirla",
        "gözden",
        "gozden",
        "geçir",
        "gecir",
        "oluştur",
        "olustur",
        "oluşturup",
        "olusturup",
        "kavram",
        "kavramları",
        "kavramlari",
        "formül",
        "formul",
        "formülleri",
        "formulleri",
        "eksik",
        "plan",
        "saat",
        "saatlik",
        "uygulama",
        "deneme",
        "pratik",
    }
)

SYSTEM_PROMPT = (
    "Sen Türkiye'deki lise öğrencileri için haftalık çalışma planı hazırlayan bir eğitim "
    "asistanısın. Sadece Türkçe yaz. Yanıtın yalnızca geçerli bir JSON nesnesi olsun; "
    "ek açıklama veya markdown ekleme. LaTeX, $ işareti ve ters eğik çizgi kullanma; "
    "sembolleri doğrudan yaz (Δ, √, x²). JSON anahtarları verilen her topic_id olmalı, "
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


def build_steps_messages(
    items: Sequence[PlannedItem],
    *,
    plan_mode: PlanMode = "remediation",
    compact: bool = False,
) -> list[dict[str, str]]:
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
        if item.maintenance_kind is not None:
            entry["maintenance_kind"] = item.maintenance_kind
        payload_items.append(entry)

    system_prompt = SYSTEM_PROMPT
    if plan_mode == "maintenance":
        system_prompt += (
            " Bu öğrenci tüm konularda başarılıdır (pekiştirme modu): "
            "`reinforcement` konularında ileri/zor seviye pratik, `spaced_repetition` konusunda "
            "ise kısa aralıklı tekrar adımları yaz."
        )
    elif compact:
        system_prompt += (
            " Öğrencinin son haftalardaki uyum oranı düşüktür; adımları 15-20 dakikalık "
            "kısa, kolay uygulanabilir küçük parçalar halinde yaz."
        )

    user_payload: dict[str, object] = {"weak_topics": payload_items}
    if plan_mode != "remediation":
        user_payload["plan_mode"] = plan_mode
    if compact:
        user_payload["compact"] = True

    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(user_payload, ensure_ascii=False),
        },
    ]


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _is_turkish_step(text: str) -> bool:
    """Enforce Turkish output (study-planner.md §4.1, NFR-11) and reject English/non-Latin text."""
    if _has_control_chars(text) or _NON_LATIN_RE.search(text) or _LATEX_RE.search(text):
        return False
    words = [w.casefold() for w in _WORD_RE.findall(text)]
    if not words:
        return False
    english_hits = sum(1 for w in words if w in _ENGLISH_WORDS)
    turkish_hits = sum(1 for w in words if w in _TURKISH_WORDS)
    has_turkish_char = any(ch in _TURKISH_CHARS for ch in text)
    if english_hits >= 2:
        return False
    if english_hits >= 1 and not has_turkish_char and turkish_hits == 0:
        return False
    return has_turkish_char or turkish_hits >= 1


def _valid_steps(raw_steps: object) -> list[PlannedStep] | None:
    """Return the two steps of one topic, or None if one of them is not valid."""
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
        if not normalized or len(normalized) > MAX_STEP_CHARS or not _is_turkish_step(normalized):
            return None
        validated.append(PlannedStep(position=idx + 1, kind=expected_kind, text=normalized))
    return validated


def parse_ai_steps(
    raw_text: str, items: Sequence[PlannedItem]
) -> dict[uuid.UUID, list[PlannedStep]] | None:
    """Return the valid topics only. A topic that is missing here keeps its default steps."""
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
        steps = _valid_steps(data.get(str(item.topic_id)))
        if steps is not None:
            result[item.topic_id] = steps
    return result or None


async def generate_ai_steps(
    gateway: CompleteGateway,
    student_id: uuid.UUID,
    items: Sequence[PlannedItem],
    *,
    job_id: uuid.UUID | None,
    now: datetime | None = None,
    deadline: datetime | None = None,
    plan_mode: PlanMode = "remediation",
    compact: bool = False,
) -> dict[uuid.UUID, list[PlannedStep]] | None:
    """Call LLM gateway once per student; return None on quota, outage, or invalid output."""
    if not items:
        return None
    messages = build_steps_messages(items, plan_mode=plan_mode, compact=compact)
    call_deadline = deadline or (
        (now or datetime.now(UTC)) + timedelta(seconds=AI_STEP_DEADLINE_SECONDS)
    )
    try:
        answer = await gateway.complete(student_id, "study_plan", messages, call_deadline, job_id)
    except (GatewayError, TimeoutError) as exc:
        log.info("Study plan AI steps fell back to defaults for %s: %s", student_id, exc)
        return None
    return parse_ai_steps(answer.text, items)
