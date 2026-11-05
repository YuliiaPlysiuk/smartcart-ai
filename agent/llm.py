
from ollama import chat
from agent.schemas import ShoppingPlan


def call_llm(
    system_prompt: str,
    user_request: str
) -> str:

    response = chat(
        model="qwen3.5:4b",
        messages=[
            {
                "role": "system",
                "content": system_prompt + (
                    "\nReturn only valid JSON matching "
                    "the supplied schema."
                ),
            },
            {
                "role": "user",
                "content": user_request,
            },
        ],
        format=ShoppingPlan.model_json_schema(),
        options={
            "temperature": 0,
        },
        think=False,
    )
    
    def seconds(ns):
        return round((ns or 0) / 1_000_000_000, 2)

    print("\nOLLAMA PERFORMANCE")
    print("Total time:", seconds(response.total_duration), "s")
    print("Model loading:", seconds(response.load_duration), "s")
    print("Prompt processing:", seconds(response.prompt_eval_duration), "s")
    print("Response generation:", seconds(response.eval_duration), "s")
    print("Output tokens:", response.eval_count)

    if response.eval_duration:
        tokens_per_second = (
            response.eval_count / (response.eval_duration / 1e9)
        )
        print("Generation speed:", round(tokens_per_second, 1), "tokens/s")

    plan = ShoppingPlan.model_validate_json(
        response.message.content
    )

    return plan.model_dump_json()
