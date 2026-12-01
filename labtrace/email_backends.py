import json
import logging
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)


class BrevoHTTPSEmailBackend(BaseEmailBackend):
    """Send emails over HTTPS (port 443) via Brevo API so Render Free SMTP blocks never hang."""

    API_URL = "https://api.brevo.com/v3/smtp/email"

    def send_messages(self, email_messages):
        if not email_messages:
            return 0

        api_key = getattr(settings, "BREVO_API_KEY", "").strip()
        if not api_key:
            if self.fail_silently:
                logger.warning("BREVO_API_KEY is not set; skipping email delivery.")
                return 0
            raise RuntimeError("BREVO_API_KEY is required when using BrevoHTTPSEmailBackend.")

        timeout = getattr(settings, "EMAIL_TIMEOUT", 10)
        sent = 0
        for message in email_messages:
            if not message.to:
                continue
            try:
                self._send_one(message, api_key, timeout)
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
                logger.exception("Failed sending email via Brevo HTTPS API.")
        return sent

    def _send_one(self, message, api_key, timeout):
        from_name, from_email = parseaddr(message.from_email or settings.DEFAULT_FROM_EMAIL)
        sender = {"email": from_email}
        if from_name:
            sender["name"] = from_name

        recipients = []
        for addr in message.to:
            name, email_addr = parseaddr(addr)
            if email_addr:
                entry = {"email": email_addr}
                if name:
                    entry["name"] = name
                recipients.append(entry)

        payload = {
            "sender": sender,
            "to": recipients,
            "subject": message.subject,
            "textContent": message.body,
        }
        for alt_content, mimetype in getattr(message, "alternatives", []):
            if mimetype == "text/html" and alt_content:
                payload["htmlContent"] = alt_content
                break

        req = urllib.request.Request(
            self.API_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "api-key": api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status >= 400:
                    raise RuntimeError(f"Brevo API returned HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Brevo API error {exc.code}: {detail}") from exc
