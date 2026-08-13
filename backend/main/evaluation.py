import logging
from dotenv import load_dotenv
from pydantic import BaseModel

from .context import EvaluationPrompt
from .model_client import (
    CHAT_COMPLETION_REASONING_EFFORT,
    active_chat_model_name,
    active_evaluation_model_name,
    chat_completion_extra_body,
    create_chat_client,
    create_evaluator_client,
    parse_json_model_response,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

load_dotenv(override=True)

model_name = active_chat_model_name()
evaluator_model_name = active_evaluation_model_name()


class Evaluation(BaseModel):
    is_acceptable: bool
    feedback: str


class ChatEvaluation:
    def __init__(self):
        self.evaluator_system_prompt = EvaluationPrompt().fetch_evaluator_system_prompt()
        self.chat_client = create_chat_client()
        self.evaluator_client = create_evaluator_client()

    def evaluate(self, reply, message, history) -> Evaluation:
        """
        Evaluate the response from the agent
        :param reply: Response from agent
        :param message: Message from user
        :param history: Conversation history
        :return: Evaluation result
        """

        messages = [
            {"role": "system", "content": self.evaluator_system_prompt},
            {
                "role": "user",
                "content": EvaluationPrompt.evaluator_user_prompt(
                    reply, message, history
                ),
            },
        ]
        try:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Return only JSON with this shape: "
                        '{"is_acceptable": boolean, "feedback": string}.'
                    ),
                }
            )
            response = self.evaluator_client.chat.completions.create(
                model=evaluator_model_name,
                messages=messages,
                reasoning_effort=CHAT_COMPLETION_REASONING_EFFORT,
                extra_body=chat_completion_extra_body(),
            )
            content = response.choices[0].message.content or ""
            return parse_json_model_response(content, Evaluation)
        except Exception as e:
            logger.error("Evaluation API call failed: %s", str(e))
            raise

    def rerun(self, system_prompt, reply, message, history, feedback):
        """
        Rerun the chat agent with the updated system prompt
        :param system_prompt: Original system chat prompt
        :param reply: Previous failed response from agent
        :param message: Message from user
        :param history: Conversation history
        :param feedback: Feedback received
        :return: Updated response from agent
        """

        updated_system_prompt = (
            system_prompt
            + "\n\n## Previous answer rejected\n"
            + "You just tried to reply, but the quality control rejected your reply\n"
        )
        updated_system_prompt += f"## Your attempted answer:\n{reply}\n\n"
        updated_system_prompt += f"## Reason for rejection:\n{feedback}\n\n"
        messages = (
            [{"role": "system", "content": updated_system_prompt}]
            + history
            + [{"role": "user", "content": message}]
        )
        try:
            response = self.chat_client.chat.completions.create(
                model=model_name,
                messages=messages,
                reasoning_effort=CHAT_COMPLETION_REASONING_EFFORT,
                extra_body=chat_completion_extra_body(),
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error("Rerun API call failed: %s", str(e))
            raise
