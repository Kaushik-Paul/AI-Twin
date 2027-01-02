import asyncio
import logging
import os
import re
from typing import Any, Optional

import httpx
from dotenv import load_dotenv

from .constants import MAILJET_SEND_URL, MAILJET_TIMEOUT_SECONDS
from .resources import get_resume_base64

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

load_dotenv(override=True)

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_email(address: str, field_name: str = "email") -> str:
    cleaned = (address or "").strip()
    if not cleaned or not _EMAIL_PATTERN.match(cleaned):
        raise ValueError(f"Invalid {field_name} address: {address!r}")
    return cleaned


class MailJetEmail:
    def __init__(self) -> None:
        self._client: Optional[httpx.AsyncClient] = None
        self._client_loop: Optional[asyncio.AbstractEventLoop] = None

    def _get_client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if (
            self._client is None
            or self._client.is_closed
            or self._client_loop is not loop
        ):
            self._client = httpx.AsyncClient(timeout=MAILJET_TIMEOUT_SECONDS)
            self._client_loop = loop
        return self._client

    def _load_config(self, require_to_email: bool = False) -> tuple[str, str, str, Optional[str]]:
        api_key = (os.getenv("MAILJET_API_KEY") or "").strip()
        api_secret = (os.getenv("MAILJET_API_SECRET") or "").strip()
        from_email = (os.getenv("MAILJET_FROM_EMAIL") or "").strip()
        to_email = (os.getenv("MAILJET_TO_EMAIL") or "").strip() or None

        missing = [
            name
            for name, value in (
                ("MAILJET_API_KEY", api_key),
                ("MAILJET_API_SECRET", api_secret),
                ("MAILJET_FROM_EMAIL", from_email),
            )
            if not value
        ]
        if require_to_email and not to_email:
            missing.append("MAILJET_TO_EMAIL")

        if missing:
            raise RuntimeError(
                f"Missing required Mailjet environment variable(s): {', '.join(missing)}"
            )

        from_email = _validate_email(from_email, "MAILJET_FROM_EMAIL")
        if to_email is not None:
            to_email = _validate_email(to_email, "MAILJET_TO_EMAIL")

        return api_key, api_secret, from_email, to_email

    async def _send_payload(
        self, payload: dict[str, Any], api_key: str, api_secret: str
    ) -> dict[str, Any]:
        client = self._get_client()
        response = await client.post(
            MAILJET_SEND_URL,
            json=payload,
            auth=(api_key, api_secret),
        )

        try:
            response_json = response.json()
        except ValueError:
            response_json = None

        if response.status_code >= 400:
            detail = response_json if response_json is not None else response.text[:500]
            raise RuntimeError(
                f"Mailjet API returned HTTP {response.status_code}: {detail}"
            )

        if not isinstance(response_json, dict):
            raise RuntimeError("Mailjet API returned an unexpected non-JSON response")

        messages = response_json.get("Messages")
        if isinstance(messages, list):
            for msg in messages:
                if isinstance(msg, dict) and msg.get("Status") != "success":
                    raise RuntimeError(
                        f"Mailjet rejected message (status={msg.get('Status')}): {msg.get('Errors')}"
                    )

        return response_json

    async def send_email(
        self,
        message: str,
        subject: str = "Notification from AI Twin",
        reply_to: Optional[str] = None,
    ) -> dict[str, Any]:
        """Send a plain-text notification email to the AI twin owner."""
        api_key, api_secret, from_email, to_email = self._load_config(require_to_email=True)

        data = {
            "Messages": [
                {
                    "From": {
                        "Email": from_email,
                        "Name": "Kaushik Paul's AI Twin",
                    },
                    "To": [
                        {
                            "Email": to_email,
                            "Name": "Ai Twin Owner",
                        }
                    ],
                    "Subject": subject,
                    "TextPart": message,
                }
            ]
        }
        if reply_to:
            data["Messages"][0]["ReplyTo"] = {"Email": _validate_email(reply_to, "reply-to email")}
        response_json = await self._send_payload(data, api_key, api_secret)
        return {
            "status": "success",
            "response": response_json,
        }

    async def send_visitor_message(
        self, message: str, name: str = "not provided", email: Optional[str] = None
    ) -> dict[str, str]:
        await self.send_email(
            f"A visitor left you a message in the AI Twin chat.\n\nName: {name}\n"
            f"Email: {email or 'not provided'}\n\n{message}",
            subject="Visitor message via AI Twin",
            reply_to=email,
        )
        return {"sent": "ok"}

    async def record_user_details(
        self, email: str, name: str = "not provided", notes: str = "not provided"
    ) -> dict[str, str]:
        validated_email = _validate_email(email, "user email")
        await self.send_email(
            f"Recording interest from\nName: {name},\nEmail: {validated_email},\nNotes: {notes}"
        )
        return {"recorded": "ok"}

    async def record_unknown_question(self, question: str) -> dict[str, str]:
        await self.send_email(
            "Recording question that was asked but I couldn't answer.\n"
            f"Question: {question}"
        )
        return {"recorded": "ok"}

    async def send_resume_to_user(self, to_email: str) -> dict[str, Any]:
        """Send the cached GCS resume PDF via Mailjet with attachment."""
        recipient = _validate_email(to_email, "recipient email")
        api_key, api_secret, from_email, _ = self._load_config(require_to_email=False)

        try:
            pdf_base64 = await get_resume_base64()
        except Exception as e:
            logger.error("Failed to fetch resume PDF: %s", str(e))
            raise RuntimeError(f"Failed to download resume: {str(e)}") from e

        data = {
            "Messages": [
                {
                    "From": {
                        "Email": from_email,
                        "Name": "Kaushik Paul's AI Twin",
                    },
                    "To": [
                        {
                            "Email": recipient,
                            "Name": "Resume Requester",
                        }
                    ],
                    "Subject": "Kaushik Paul's Resume | AI Twin",
                    "TextPart": (
                        "Hi,\n\nThank you for your interest! Please find my resume attached. "
                        "This email was sent automatically by Kaushik Paul's AI Twin.\n\n"
                        "Best regards,\nKaushik Paul's AI Twin"
                    ),
                    "HTMLPart": (
                        "<p>Hi,</p><p>Thank you for your interest! Please find my resume attached. "
                        "This email was sent automatically by <strong>Kaushik Paul's AI Twin</strong>.</p>"
                        "<p>Best regards,<br>Kaushik Paul's AI Twin</p>"
                    ),
                    "Attachments": [
                        {
                            "ContentType": "application/pdf",
                            "Filename": "Kaushik_Paul_Resume.pdf",
                            "Base64Content": pdf_base64,
                        }
                    ],
                }
            ]
        }

        try:
            response_json = await self._send_payload(data, api_key, api_secret)
            logger.info("Resume sent successfully to %s", recipient)
            return {
                "status": "success",
                "message": f"Resume sent to {recipient}",
                "response": response_json,
            }
        except Exception as e:
            logger.error("Failed to send resume to %s: %s", recipient, str(e))
            raise
