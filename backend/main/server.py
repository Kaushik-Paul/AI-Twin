from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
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
from .guardrails import (
    MAX_MESSAGE_CHARS,
    MESSAGE_TOO_LONG_REPLY,
    ChatContext,
    OutputGuard,
    build_model_input,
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
    session_id: Optional[str] = None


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
    # The UI calls this on page load, so the first chat finds the resume already cached.
    await get_resume_text_async()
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

        chat_context = ChatContext.from_conversation(conversation, request.message)

        try:
            agent_result = await Runner.run(
                chat_agent,
                input=build_model_input(conversation, request.message),
                context=chat_context,
            )
        except Exception as e:
            logger.error("Agent runner failed for session_id=%s: %s", session_id, str(e))
            raise HTTPException(status_code=500, detail="Something went wrong while processing your request")

        assistant_response = agent_result.final_output or ""
        if isinstance(assistant_response, dict):
            assistant_response = json.dumps(assistant_response, ensure_ascii=False)
        elif not isinstance(assistant_response, str):
            assistant_response = str(assistant_response)

        violation = output_guard.violation(assistant_response)
        if violation:
            logger.warning("Reply blocked for session_id=%s, reason=%s", session_id, violation)
            assistant_response = replacement_reply(violation, chat_context)

        conversation.append(
            {"role": "user", "content": request.message, "timestamp": datetime.now().isoformat()}
        )
        assistant_entry = {
            "role": "assistant",
            "content": assistant_response,
            "timestamp": datetime.now().isoformat(),
        }
        if chat_context.resume_recipient:
            assistant_entry["resume_sent_to"] = chat_context.resume_recipient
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
async def get_conversation(session_id: str):
    """Retrieve conversation history"""
    try:
        conversation = load_conversation(session_id)
        return {"session_id": session_id, "messages": conversation}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
