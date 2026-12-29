"""Message transports. Live SMS and WhatsApp adapters plug in here once credentials exist."""

import json
import smtplib
from dataclasses import asdict, dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

from app.clock import now
from app.config import get_settings
from app.providers import PermanentError, TransientError


@dataclass(frozen=True)
class Outgoing:
    id: str  # stable across retries; pass to providers as their idempotency key
    channel: str
    to: str
    subject: str
    body: str


class MessageProvider(Protocol):
    name: str

    def send(self, message: Outgoing) -> str:
        """Return the provider's message id, or raise TransientError/PermanentError."""


class FakeProvider:
    """Writes messages to var/fake-outbox so a developer can read them. Sends nothing."""

    name = "fake"

    def send(self, message: Outgoing) -> str:
        outbox = Path(get_settings().storage_dir).parent / "fake-outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        record = asdict(message) | {"sent_at": now().isoformat()}
        (outbox / f"{message.id}.json").write_text(json.dumps(record, indent=2))
        return f"fake-{message.id}"


class SmtpProvider:
    name = "smtp"

    def send(self, message: Outgoing) -> str:
        s = get_settings()
        mail = EmailMessage()
        mail["From"], mail["To"], mail["Subject"] = s.email_from, message.to, message.subject
        mail["Message-ID"] = f"<{message.id}@upkeep>"
        mail.set_content(message.body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as client:
                if s.smtp_starttls:
                    client.starttls()
                if s.smtp_username:
                    client.login(s.smtp_username, s.smtp_password)
                client.send_message(mail)
        except smtplib.SMTPRecipientsRefused as exc:
            codes = [code for code, _ in exc.recipients.values()]
            kind = PermanentError if all(c >= 500 for c in codes) else TransientError
            raise kind(f"recipient refused ({codes})") from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise TransientError(f"smtp error: {type(exc).__name__}") from exc
        return mail["Message-ID"]


class DisabledProvider:
    name = "disabled"

    def send(self, message: Outgoing) -> str:
        raise PermanentError(f"No {message.channel} provider is configured")


def provider_for(channel: str) -> MessageProvider:
    configured = getattr(get_settings(), f"{channel}_provider")
    return {"fake": FakeProvider, "smtp": SmtpProvider, "disabled": DisabledProvider}[configured]()
