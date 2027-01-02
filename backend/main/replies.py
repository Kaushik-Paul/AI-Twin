"""Run the agent and release its reply one guarded sentence at a time."""

import logging
import re
from typing import Awaitable, Callable, Dict, List, Optional, Tuple

from agents import Runner

from .chat_agents import chat_agent
from .github_projects import repair_project_links
from .guardrails import (
    ChatContext,
    OutputGuard,
    correction_note,
    is_acceptable_after_retry,
    replacement_reply,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

Emit = Callable[[dict], Awaitable[None]]

_RELEASE_POINT = re.compile(r"(?<=[.!?:])\s+|\n+")
_TOOL_STATUS = {
    "send_resume_to_user": "Emailing the resume",
    "send_message_to_kaushik": "Passing your message on",
    "get_github_projects": "Looking up live projects",
}


async def _attempt(
    model_input: List[Dict[str, str]], context: ChatContext, guard: OutputGuard, emit: Emit
) -> Tuple[str, Optional[str]]:
    """One agent run. Returns the reply and the violation that ended it, if any."""
    run = Runner.run_streamed(chat_agent, input=model_input, context=context)
    text, shown = "", 0
    async for event in run.stream_events():
        if event.type != "raw_response_event":
            continue
        kind = event.data.type
        if kind == "response.created":
            # A new model turn. Text from the turn before a tool call is not part of the reply.
            if shown:
                await emit({"type": "replace", "text": ""})
            text, shown = "", 0
        elif kind == "response.output_item.added" and event.data.item.type == "function_call":
            status = _TOOL_STATUS.get(event.data.item.name)
            if status:
                await emit({"type": "status", "text": status})
        elif kind == "response.output_text.delta":
            text += event.data.delta
            points = [match.end() for match in _RELEASE_POINT.finditer(text, shown)]
            if not points:
                continue
            violation = guard.partial_violation(text, context)
            if violation:
                run.cancel()
                return text, violation
            await emit({"type": "delta", "text": repair_project_links(text[shown : points[-1]])})
            shown = points[-1]
    reply = str(run.final_output or "")
    return reply, guard.violation(reply, context)


async def generate_reply(
    model_input: List[Dict[str, str]],
    context: ChatContext,
    guard: OutputGuard,
    emit: Emit,
    session_id: str,
) -> str:
    """Return the final reply. It can differ from the text already emitted, so show it in full."""
    reply, violation = await _attempt(model_input, context, guard, emit)
    note = correction_note(violation, context) if violation else None
    if note:
        logger.warning("Reply retried for session_id=%s, reason=%s", session_id, violation)
        await emit({"type": "replace", "text": ""})
        reply, violation = await _attempt(
            model_input + [{"role": "system", "content": note}], context, guard, emit
        )
    if violation and not is_acceptable_after_retry(violation):
        logger.warning("Reply blocked for session_id=%s, reason=%s", session_id, violation)
        return replacement_reply(violation, context)
    return repair_project_links(reply)
