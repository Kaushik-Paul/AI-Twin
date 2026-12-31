import json
import os
from pathlib import Path

from agents import Model, ModelSettings, OpenAIChatCompletionsModel
from dotenv import load_dotenv
from openai import AsyncOpenAI, OpenAI
from openai.types.shared import Reasoning
from pydantic import BaseModel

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


def active_evaluation_model_name() -> str:
    return _env_required("EVALUATOR_MODEL")


def create_agent_model() -> Model:
    client = AsyncOpenAI(
        base_url=_env_required("BASE_URL"),
        api_key=_env_required("API_KEY"),
    )
    return OpenAIChatCompletionsModel(
        model=active_chat_model_name(),
        openai_client=client,
    )


def create_chat_client() -> OpenAI:
    return OpenAI(
        base_url=_env_required("BASE_URL"),
        api_key=_env_required("API_KEY"),
    )


def create_evaluator_client() -> OpenAI:
    return OpenAI(
        base_url=_env_required("EVALUATOR_BASE_URL"),
        api_key=_env_required("EVALUATOR_API_KEY"),
    )


def parse_json_model_response(content: str, schema: type[BaseModel]) -> BaseModel:
    try:
        return schema.model_validate_json(content)
    except Exception:
        stripped = content.strip()
        if stripped.startswith("```"):
            stripped = stripped.removeprefix("```json").removeprefix("```").strip()
            stripped = stripped.removesuffix("```").strip()

        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end == -1 or end < start:
            raise

        return schema.model_validate(json.loads(stripped[start : end + 1]))
