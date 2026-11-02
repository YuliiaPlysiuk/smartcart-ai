from agent.schemas import ShoppingPlan
from agent.llm import call_llm


SYSTEM_PROMPT = """
You are the request-understanding component of a grocery shopping agent.

Convert the user's shopping request into structured JSON.

Rules:
- Do not invent specific Kroger products.
- Do not invent prices, UPCs, brands, or availability.
- Extract budget, servings, exclusions, and preferences when provided.
- Break high-level meal requests into grocery requirements.
- Generate 1-3 short product-search queries for each required item.
- Return only JSON matching the required schema.
"""


def validate_plan(raw_json: str) -> ShoppingPlan:
    return ShoppingPlan.model_validate_json(raw_json)


def parse_request(user_request: str) -> ShoppingPlan:
    raw_json = call_llm(
        system_prompt=SYSTEM_PROMPT,
        user_request=user_request
    )

    return validate_plan(raw_json)