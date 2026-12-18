"""Failure codes of a source and their messages for the student (sources.md section 3).

The codes go to `Source.failure_code` and `Job.error_code` (free strings in the contract).
The upload page (WBS-4.5) can change the Turkish messages.
"""

UNREADABLE_FILE = "unreadable_file"
ENCRYPTED_FILE = "encrypted_file"
NO_READABLE_TEXT = "no_readable_text"
AI_UNAVAILABLE = "ai_unavailable"
STORAGE_UNAVAILABLE = "storage_unavailable"

MESSAGES = {
    UNREADABLE_FILE: "Dosya açılamadı. Dosya bozuk olabilir.",
    ENCRYPTED_FILE: "Dosya şifreli. Şifresiz bir PDF yükle.",
    NO_READABLE_TEXT: "Dosyada okunabilir metin yok. Taranmış bir belge olabilir.",
    AI_UNAVAILABLE: "Yapay zekâ hizmetine şu an ulaşılamıyor. Lütfen tekrar dene.",
    STORAGE_UNAVAILABLE: "Dosya okunamadı. Lütfen tekrar dene.",
}


class SourceError(Exception):
    """A known failure of a source. The job fails with this code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = MESSAGES[code]


class DeadlinePassed(Exception):
    """The 2-minute limit of the job is over (NFR-18). The job fails with `timeout`."""
