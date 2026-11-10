"""Configurable shopping-plan LLM: OpenAI or local Ollama.

All callers retain the existing call_llm(system_prompt, user_request) -> JSON API.
"""
import os
from dotenv import load_dotenv
from agent.schemas import ShoppingPlan

load_dotenv()


def call_llm(system_prompt: str, user_request: str) -> str:
    provider = os.getenv("LLM_PROVIDER", "openai").strip().lower()
    if provider == "openai":
        from openai import OpenAI

        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("Set OPENAI_API_KEY in .env before using OpenAI")
        client = OpenAI(timeout=120.0, max_retries=2)
        response = client.responses.parse(
            model=os.getenv("OPENAI_MODEL", "gpt-6.1-sol"),
            instructions=system_prompt,
            input=user_request,
            text_format=ShoppingPlan,
            reasoning={"effort": os.getenv("OPENAI_REASONING_EFFORT", "medium")},
            store=False,
        )
        plan = response.output_parsed
        if plan is None:
            raise RuntimeError("OpenAI returned no parsed ShoppingPlan")
        if response.usage:
            print(
                "OPENAI USAGE:",
                "input=", response.usage.input_tokens,
                "output=", response.usage.output_tokens,
            )
        return plan.model_dump_json()
    if provider == "ollama":
        from ollama import chat

        response = chat(
            model=os.getenv("OLLAMA_MODEL", "qwen3.5:4b"),
            messages=[
                {"role": "system", "content": system_prompt + "\nReturn only JSON matching the schema."},
                {"role": "user", "content": user_request},
            ],
            format=ShoppingPlan.model_json_schema(),
            options={"temperature": 0},
            think=False,
        )
        return ShoppingPlan.model_validate_json(response.message.content).model_dump_json()
    raise ValueError("LLM_PROVIDER must be 'openai' or 'ollama'")
