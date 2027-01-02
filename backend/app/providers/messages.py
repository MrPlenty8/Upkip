"""Message transports. A live SMS adapter plugs in here once an account exists."""

import http.client
import json
import smtplib
import urllib.error
import urllib.request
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
    name: str = ""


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
        mail["Message-ID"] = f"<{message.id}@upkip>"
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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the access token to another address."""

    def redirect_request(self, *args):
        return None


_opener = urllib.request.build_opener(_NoRedirect)
STOP_LINE = "Reply STOP to stop WhatsApp updates."
# Meta error codes that mean "later", from the Cloud API error reference.
RETRY_CODES = {2, 4, 80007, 130429, 131000, 131016, 131056, 133004}


class CloudWhatsApp:
    """Meta's WhatsApp Cloud API. Every message uses one approved template with two gaps: name and text."""

    name = "whatsapp-cloud"

    def payload(self, message: Outgoing) -> dict:
        s = get_settings()
        text = message.body.removeprefix(f"Hello {message.name},").removesuffix(STOP_LINE)
        gaps = [message.name or "there", " ".join(text.split())[:900]]
        return {
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": message.to, "type": "template",
            "template": {"name": s.whatsapp_template, "language": {"code": s.whatsapp_template_language},
                         "components": [{"type": "body", "parameters": [{"type": "text", "text": g} for g in gaps]}]},
        }

    def send(self, message: Outgoing) -> str:
        s = get_settings()
        request = urllib.request.Request(  # noqa: S310 - fixed https address from settings
            f"{s.whatsapp_graph_url}/{s.whatsapp_phone_id}/messages", data=json.dumps(self.payload(message)).encode(),
            method="POST", headers={"Content-Type": "application/json", "Authorization": f"Bearer {s.whatsapp_token}"})
        try:
            with _opener.open(request, timeout=15) as reply:
                return json.load(reply)["messages"][0]["id"]
        except urllib.error.HTTPError as exc:
            try:
                code = int(json.load(exc)["error"]["code"])
            except (ValueError, KeyError, TypeError):
                code = 0
            kind = TransientError if exc.code >= 500 or exc.code == 429 or code in RETRY_CODES else PermanentError
            raise kind(f"WhatsApp refused the message (HTTP {exc.code}, code {code})") from None
        except (OSError, http.client.HTTPException) as exc:
            raise TransientError(f"WhatsApp did not answer ({type(exc).__name__})") from None
        except (ValueError, KeyError, IndexError, TypeError):
            # It may have been sent, so trying again could send it twice.
            raise PermanentError("WhatsApp gave an answer we do not understand") from None


class DisabledProvider:
    name = "disabled"

    def send(self, message: Outgoing) -> str:
        raise PermanentError(f"No {message.channel} provider is configured")


def provider_for(channel: str) -> MessageProvider:
    configured = getattr(get_settings(), f"{channel}_provider")
    return {"fake": FakeProvider, "smtp": SmtpProvider, "cloud": CloudWhatsApp, "disabled": DisabledProvider}[configured]()
