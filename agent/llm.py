import os

from dotenv import load_dotenv


load_dotenv()


def call_llm(system_prompt: str, user_request: str) -> str:
    """
    Send the system prompt and user request to an LLM.

    Returns:
        The model response as a JSON string.
    """

    raise NotImplementedError(
        "LLM provider has not been configured yet."
    )