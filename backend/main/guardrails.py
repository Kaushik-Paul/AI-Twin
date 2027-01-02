"""Deterministic guardrails: limits on input, tool side effects, and output.

These run in code, so a prompt injection cannot talk its way past them.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

MAX_MESSAGE_CHARS = 8000
MAX_HISTORY_MESSAGES = 20
MAX_RESUME_SENDS_PER_SESSION = 3
MAX_OWNER_NOTIFICATIONS_PER_MESSAGE = 3

LEAK_RUN_WORDS = 12

MESSAGE_TOO_LONG_REPLY = (
    "That message is a bit too long for me to take in at once. "
    "Could you shorten it and send it again?"
)
BLOCKED_REPLY = (
    "I can't share that, but I'm happy to talk about my experience, projects, "
    "or skills. What would you like to know?"
)

RETRY_REPLY = "Sorry, I lost my train of thought there. Could you ask me that again?"

_EMAIL_IN_TEXT = re.compile(r"[a-z0-9._%+'-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", re.IGNORECASE)
# Models sometimes print their native tool-call tokens as text, e.g. "<｜DSML｜ calls>".
_TOOL_MARKUP = re.compile(r"<｜|<\|[a-z_]+\||</?tool_call", re.IGNORECASE)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def extract_emails(text: str) -> set[str]:
    return {match.lower() for match in _EMAIL_IN_TEXT.findall(text or "")}


@dataclass
class ChatContext:
    """Per-message state used to authorize tool calls."""

    visitor_emails: set[str] = field(default_factory=set)
    previous_resume_sends: int = 0
    resume_recipient: Optional[str] = None
    owner_notifications: int = 0
    recorded_emails: set[str] = field(default_factory=set)

    @classmethod
    def from_conversation(cls, conversation: List[Dict], message: str) -> "ChatContext":
        emails = extract_emails(message)
        sends = 0
        for entry in conversation:
            if entry.get("role") == "user":
                emails |= extract_emails(entry.get("content", ""))
            elif entry.get("resume_sent_to"):
                sends += 1
        return cls(visitor_emails=emails, previous_resume_sends=sends)

    def reserve_resume_send(self, email: str) -> Optional[str]:
        """Claim this message's single resume send. Returns a reason if refused."""
        recipient = normalize_email(email)
        if recipient not in self.visitor_emails:
            return "the visitor has not typed that email address. Ask them for it."
        if self.resume_recipient is not None:
            return (
                f"only one resume can be sent per message, and it is going to "
                f"{self.resume_recipient}."
            )
        if self.previous_resume_sends >= MAX_RESUME_SENDS_PER_SESSION:
            return "the resume limit for this conversation has been reached."
        self.resume_recipient = recipient
        return None

    def release_resume_send(self) -> None:
        self.resume_recipient = None

    def claim_contact(self, email: str) -> bool:
        """True the first time a contact is recorded in this message."""
        contact = normalize_email(email)
        if contact in self.recorded_emails:
            return False
        self.recorded_emails.add(contact)
        return True

    def reserve_owner_notification(self) -> bool:
        if self.owner_notifications >= MAX_OWNER_NOTIFICATIONS_PER_MESSAGE:
            return False
        self.owner_notifications += 1
        return True


def build_model_input(conversation: List[Dict], message: str) -> List[Dict[str, str]]:
    """Real role-separated turns, so visitor text cannot pose as another role."""
    history = [
        {"role": entry["role"], "content": entry["content"]}
        for entry in conversation[-MAX_HISTORY_MESSAGES:]
        if entry.get("role") in ("user", "assistant") and entry.get("content")
    ]
    return history + [{"role": "user", "content": message}]


def _word_runs(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9_]+", text.lower())
    return {
        tuple(words[i : i + LEAK_RUN_WORDS])
        for i in range(len(words) - LEAK_RUN_WORDS + 1)
    }


class OutputGuard:
    def __init__(self, private_instructions: str) -> None:
        self._private_runs = _word_runs(private_instructions)

    def violation(self, reply: str) -> Optional[str]:
        if not reply.strip():
            return "empty_reply"
        if _TOOL_MARKUP.search(reply):
            return "tool_markup"
        if not self._private_runs.isdisjoint(_word_runs(reply)):
            return "instruction_leak"
        return None


def replacement_reply(violation: str, context: ChatContext) -> str:
    """Safe reply to show instead of a blocked one, staying true to what the tools did."""
    if context.resume_recipient:
        return (
            f"Done, I've emailed my resume to {context.resume_recipient}. "
            "If it doesn't show up soon, check your spam folder."
        )
    return BLOCKED_REPLY if violation == "instruction_leak" else RETRY_REPLY
