from agent.schemas import ShoppingPlan, ShoppingItem
from agent.parser import validate_plan


def test_old_schema_still_loads():
    old = {
        "goal": "grocery shopping", "servings": None,
        "assumed_servings": None, "ingredients_inferred": False,
        "budget": None, "exclude_items": [], "preferences": [],
        "items": [{"name": "milk", "source": "explicit", "quantity": 1, "unit": "gallon"}],
    }
    plan = validate_plan(__import__("json").dumps(old))
    assert plan.items[0].name == "milk"
    assert plan.context.refrigeration_available is None
    assert plan.meals == []


def test_rich_plan_still_has_existing_retrieval_fields():
    p = ShoppingPlan(
        goal="camping", items=[ShoppingItem(name="oatmeal", source="inferred",
                         search_queries=["instant oatmeal"], intent="shelf-stable breakfast",
                         required_attributes=["shelf stable before opening"])],
        ingredients_inferred=True,
    )
    assert p.items[0].search_queries == ["instant oatmeal"]
    assert p.items[0].intent == "shelf-stable breakfast"
