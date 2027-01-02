from fastapi import FastAPI, HTTPException, Header, Path
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import asyncio
import os
import logging
from dotenv import load_dotenv
from typing import Optional
import json
import uuid
from datetime import datetime
from agents import Runner

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

from .chat_agents import chat_agent
from .context import ChatPrompt
from .conversation import load_conversation, save_conversation
from .github_projects import repair_project_links, warm_projects
from .guardrails import (
    MAX_MESSAGE_CHARS,
    MESSAGE_TOO_LONG_REPLY,
    SESSION_ID_PATTERN,
    ChatContext,
    OutputGuard,
    build_model_input,
    clean_visitor_text,
    correction_note,
    is_acceptable_after_retry,
    replacement_reply,
)
from .model_client import active_chat_model_name
from .resources import get_resume_text_async

# Load environment variables
load_dotenv(override=True)

model_name = active_chat_model_name()
output_guard = OutputGuard(ChatPrompt.instructions())
app = FastAPI()
USE_S3 = os.getenv("USE_S3", "false").lower() == "true"

# Chat endpoint API key enforcement settings
CHAT_ENDPOINT_API_KEY = os.getenv("CHAT_ENDPOINT_API_KEY")
CHECK_CHAT_API_KEY = os.getenv("CHECK_CHAT_API_KEY", "false").lower() == "true"

# Configure CORS
origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Request/Response models
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = Field(default=None, pattern=SESSION_ID_PATTERN)


class ChatResponse(BaseModel):
    response: str
    session_id: str

async def _generate_reply(model_input: list, chat_context: ChatContext) -> str:
    result = await Runner.run(chat_agent, input=model_input, context=chat_context)
    reply = result.final_output or ""
    if isinstance(reply, dict):
        return json.dumps(reply, ensure_ascii=False)
    return str(reply)


@app.get("/")
async def root():
    return {
        "message": "AI Digital Twin API",
        "memory_enabled": True,
        "storage": "S3" if USE_S3 else "local",
        "ai_model": model_name,
    }


@app.get("/health")
async def health_check():
    # The UI calls this on page load, so the first chat finds these already cached.
    await asyncio.gather(get_resume_text_async(), warm_projects())
    return {
        "message": "AI Digital Twin of Kaushik Paul",
        "status": "healthy",
        "memory_enabled": True,
        "response": "Responses are protected by input, tool and output guardrails."
    }


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, x_api_key: str = Header(None, alias="x-api-key")):
    try:
        # Validate API key if enforcement is enabled
        if CHECK_CHAT_API_KEY:
            if x_api_key is None or x_api_key != CHAT_ENDPOINT_API_KEY:
                logger.warning("Unauthorized chat request: invalid API key")
                raise HTTPException(status_code=401, detail="Invalid API key for chat endpoint")

        # Generate session ID if not provided
        session_id = request.session_id or str(uuid.uuid4())

        if len(request.message) > MAX_MESSAGE_CHARS:
            return ChatResponse(response=MESSAGE_TOO_LONG_REPLY, session_id=session_id)

        # Load conversation history
        conversation = load_conversation(session_id)

        message = clean_visitor_text(request.message)
        chat_context = ChatContext.from_conversation(conversation, message)
        model_input = build_model_input(conversation, message)

        try:
            assistant_response = await _generate_reply(model_input, chat_context)
            violation = output_guard.violation(assistant_response, chat_context)
            note = correction_note(violation, chat_context) if violation else None
            if note:
                logger.warning("Reply retried for session_id=%s, reason=%s", session_id, violation)
                assistant_response = await _generate_reply(
                    model_input + [{"role": "system", "content": note}], chat_context
                )
                violation = output_guard.violation(assistant_response, chat_context)
        except Exception as e:
            logger.error("Agent runner failed for session_id=%s: %s", session_id, str(e))
            raise HTTPException(status_code=500, detail="Something went wrong while processing your request")

        if violation and not is_acceptable_after_retry(violation):
            logger.warning("Reply blocked for session_id=%s, reason=%s", session_id, violation)
            assistant_response = replacement_reply(violation, chat_context)
        assistant_response = repair_project_links(assistant_response)

        conversation.append(
            {"role": "user", "content": message, "timestamp": datetime.now().isoformat()}
        )
        assistant_entry = {
            "role": "assistant",
            "content": assistant_response,
            "timestamp": datetime.now().isoformat(),
        }
        if chat_context.resume_recipient:
            assistant_entry["resume_sent_to"] = chat_context.resume_recipient
        if chat_context.owner_notified:
            assistant_entry["owner_notified"] = True
        if chat_context.visitor_message_sent:
            assistant_entry["visitor_message_sent"] = True
        conversation.append(assistant_entry)

        # Save conversation
        save_conversation(session_id, conversation)

        return ChatResponse(response=assistant_response, session_id=session_id)

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error in chat endpoint: %s", str(e))
        raise HTTPException(status_code=500, detail="Something went wrong while processing your request")


@app.get("/conversation/{session_id}")
async def get_conversation(session_id: str = Path(pattern=SESSION_ID_PATTERN)):
    """Retrieve conversation history"""
    try:
        conversation = load_conversation(session_id)
        return {"session_id": session_id, "messages": conversation}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
