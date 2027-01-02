from fastapi import FastAPI, HTTPException, Header, Path
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
import asyncio
import os
import logging
from dotenv import load_dotenv
from typing import AsyncIterator, Optional
import json
import uuid
from datetime import datetime

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

from .context import ChatPrompt
from .conversation import load_conversation, save_conversation
from .github_projects import warm_projects
from .guardrails import (
    MAX_MESSAGE_CHARS,
    MESSAGE_TOO_LONG_REPLY,
    SESSION_ID_PATTERN,
    ChatContext,
    OutputGuard,
    build_model_input,
    clean_visitor_text,
)
from .model_client import active_chat_model_name
from .replies import Emit, generate_reply
from .resources import get_resume_text_async

# Load environment variables
load_dotenv(override=True)

model_name = active_chat_model_name()
output_guard = OutputGuard(ChatPrompt.instructions())
# asyncio keeps only weak references to tasks
_running_replies: set[asyncio.Task] = set()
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
    stream: bool = False


class ChatResponse(BaseModel):
    response: str
    session_id: str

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
    """Reply as JSON, or as server-sent events when `stream` is true."""
    if CHECK_CHAT_API_KEY and (x_api_key is None or x_api_key != CHAT_ENDPOINT_API_KEY):
        logger.warning("Unauthorized chat request: invalid API key")
        raise HTTPException(status_code=401, detail="Invalid API key for chat endpoint")

    if request.stream:
        return StreamingResponse(
            _stream_events(request),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        )
    try:
        return await _answer(request, _ignore_event)
    except Exception as e:
        logger.error("Chat request failed: %s", str(e))
        raise HTTPException(status_code=500, detail="Something went wrong while processing your request")


async def _ignore_event(_event: dict) -> None:
    pass


async def _stream_events(request: ChatRequest) -> AsyncIterator[str]:
    """Events: delta, replace, status, then one done or error.

    The work runs in its own task, so a visitor who leaves mid-reply cannot stop
    the conversation (and its email limits) from being saved.
    """
    events: asyncio.Queue = asyncio.Queue()

    async def work() -> None:
        try:
            answer = await _answer(request, events.put)
            await events.put({"type": "done", **answer.model_dump()})
        except Exception as e:
            logger.error("Streamed chat request failed: %s", str(e))
            await events.put({"type": "error"})
        await events.put(None)

    task = asyncio.create_task(work())
    _running_replies.add(task)
    task.add_done_callback(_running_replies.discard)
    while (event := await events.get()) is not None:
        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def _answer(request: ChatRequest, emit: Emit) -> ChatResponse:
    session_id = request.session_id or str(uuid.uuid4())
    if len(request.message) > MAX_MESSAGE_CHARS:
        return ChatResponse(response=MESSAGE_TOO_LONG_REPLY, session_id=session_id)

    conversation = load_conversation(session_id)
    message = clean_visitor_text(request.message)
    chat_context = ChatContext.from_conversation(conversation, message)
    model_input = build_model_input(conversation, message)

    assistant_response = await generate_reply(
        model_input, chat_context, output_guard, emit, session_id
    )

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
    save_conversation(session_id, conversation)

    return ChatResponse(response=assistant_response, session_id=session_id)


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
