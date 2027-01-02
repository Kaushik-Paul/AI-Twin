import os
from pathlib import Path

from agents import Model, ModelSettings, OpenAIChatCompletionsModel
from dotenv import load_dotenv
from openai import AsyncOpenAI
from openai.types.shared import Reasoning

load_dotenv(override=True)
load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=True)

CHAT_COMPLETION_REASONING_EFFORT = "none"


def chat_completion_extra_body() -> dict[str, object]:
    return {"reasoning": {"effort": CHAT_COMPLETION_REASONING_EFFORT}}


def chat_completion_model_settings() -> ModelSettings:
    return ModelSettings(
        reasoning=Reasoning(effort=CHAT_COMPLETION_REASONING_EFFORT),
        extra_body=chat_completion_extra_body(),
    )


def _env_required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def active_chat_model_name() -> str:
    return _env_required("MODEL")


def create_agent_model() -> Model:
    client = AsyncOpenAI(
        base_url=_env_required("BASE_URL"),
        api_key=_env_required("API_KEY"),
    )
    return OpenAIChatCompletionsModel(
        model=active_chat_model_name(),
        openai_client=client,
    )
