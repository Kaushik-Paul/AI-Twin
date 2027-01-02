import asyncio
import logging
from dotenv import load_dotenv
from agents import Agent, RunContextWrapper, function_tool, set_tracing_disabled

from typing import Optional
from .constants import RESUME_URL
from .context import ChatPrompt
from .email_sender import MailJetEmail
from .guardrails import ChatContext, normalize_email
from .model_client import chat_completion_model_settings, create_agent_model
from .resources import facts, get_resume_text_async

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

load_dotenv(override=True)

set_tracing_disabled(True)

send_email_client = MailJetEmail()

@function_tool
async def record_user_details(
    ctx: RunContextWrapper[ChatContext],
    email: str,
    name: Optional[str] = None,
    notes: Optional[str] = None,
) -> str:
    """Pass a visitor's contact details to Kaushik so he can follow up.

    Args:
        email: The visitor's email address, exactly as they typed it.
        name: The visitor's name, if they gave one.
        notes: Short context, such as what they are interested in.
    """
    if normalize_email(email) not in ctx.context.visitor_emails:
        return "FAILED: the visitor has not typed that email address. Ask them for it."
    if not ctx.context.claim_contact(email):
        return "SUCCESS: contact details were already passed on to Kaushik."
    if not ctx.context.reserve_owner_notification():
        return "FAILED: notification limit reached for this message."
    try:
        await send_email_client.record_user_details(
            email=email,
            name=name or "not provided",
            notes=notes or "not provided",
        )
        ctx.context.owner_notified = True
        return "SUCCESS: contact details passed on to Kaushik."
    except Exception as e:
        logger.error("record_user_details failed: %s", str(e))
        return f"FAILED: details were not recorded. The visitor can email {facts['email']} directly."

@function_tool
async def record_unknown_question(ctx: RunContextWrapper[ChatContext], question: str) -> str:
    """Log a genuine question about Kaushik that the profile and conversation cannot answer.

    Args:
        question: The visitor's question.
    """
    if not ctx.context.reserve_owner_notification():
        return "FAILED: notification limit reached for this message."
    try:
        await send_email_client.record_unknown_question(question)
        ctx.context.owner_notified = True
        return "SUCCESS: question logged for Kaushik."
    except Exception as e:
        logger.error("record_unknown_question failed: %s", str(e))
        return "FAILED: question was not logged."

async def _notify_resume_request(
    context: ChatContext, email: str, name: Optional[str]
) -> None:
    """Best effort: a failed notification must not fail the resume send."""
    if context.previous_resume_sends or not context.claim_contact(email):
        return
    try:
        await send_email_client.record_user_details(
            email=email, name=name or "not provided", notes="Requested the resume via chat"
        )
        context.owner_notified = True
    except Exception as e:
        logger.error("Resume request notification failed: %s", str(e))

@function_tool
async def send_resume_to_user(
    ctx: RunContextWrapper[ChatContext], email: str, name: Optional[str] = None
) -> str:
    """Email Kaushik's resume (CV) PDF to the visitor. This really sends the email.

    Call this whenever the visitor wants the resume and their email address is known,
    including when they ask for it to be sent again. It also passes their contact
    details to Kaushik, so record_user_details is not needed as well.

    Args:
        email: The visitor's email address, exactly as they typed it.
        name: The visitor's name, if they gave one.
    """
    refusal = ctx.context.reserve_resume_send(email)
    if refusal:
        return f"FAILED: {refusal} The resume can also be downloaded at {RESUME_URL}"
    try:
        await asyncio.gather(
            send_email_client.send_resume_to_user(to_email=email),
            _notify_resume_request(ctx.context, email, name),
        )
        return f"SUCCESS: resume emailed to {normalize_email(email)}."
    except Exception as e:
        ctx.context.release_resume_send()
        logger.error("send_resume_to_user failed: %s", str(e))
        return (
            "FAILED: the email could not be sent right now. "
            f"Give the visitor this direct download link instead: {RESUME_URL}"
        )

async def _chat_agent_instructions(_context, _agent) -> str:
    resume_text = await get_resume_text_async()
    return ChatPrompt.prompt(resume_text=resume_text)


chat_agent = Agent[ChatContext](
    name="Digital Twin Agent",
    instructions=_chat_agent_instructions,
    tools=[record_user_details, record_unknown_question, send_resume_to_user],
    model=create_agent_model(),
    model_settings=chat_completion_model_settings(),
)
