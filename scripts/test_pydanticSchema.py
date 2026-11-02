from app.kroger_client import KrogerClient
from agent.parser import validate_plan


def test_schema():
    print("\n--- Testing Pydantic schema ---")

    raw_json = """
    {
        "goal": "make chicken tacos",
        "servings": 4,
        "budget": 35.0,
        "exclude_items": ["onions"],
        "preferences": ["low-fat cheese"],
        "items": [
            {
                "name": "chicken breast",
                "quantity": 1,
                "search_queries": [
                    "chicken breast",
                    "boneless skinless chicken breast"
                ]
            },
            {
                "name": "tortillas",
                "quantity": 1,
                "search_queries": [
                    "taco tortillas"
                ]
            }
        ]
    }
    """

    plan = validate_plan(raw_json)

    print("Schema validation: PASSED")
    print("Goal:", plan.goal)
    print("Servings:", plan.servings)
    print("Budget:", plan.budget)
    print("Excluded:", plan.exclude_items)
    print("First item:", plan.items[0].name)


def test_kroger_client():
    print("\n--- Testing KrogerClient ---")

    client = KrogerClient()

    print("KrogerClient created successfully")
    print("Base URL:", client.base_url)

    return client
    
    
def test_invalid_schema():
    print("\n--- Testing invalid schema ---")

    raw_json = """
    {
        "goal": "make tacos",
        "servings": 0,
        "budget": -20,
        "exclude_items": [],
        "preferences": [],
        "items": []
    }
    """

    try:
        validate_plan(raw_json)
        print("ERROR: invalid data was accepted")
    except Exception as error:
        print("Invalid data correctly rejected")
        print(type(error).__name__)
        
        
def test_client_token(client):
    print("\n--- Testing Kroger client token ---")

    token = client.get_client_token()

    if token:
        print("Client credentials token: PASSED")
    else:
        print("Client credentials token: FAILED")
        
        
def test_locations(client):
    print("\n--- Testing locations ---")

    result = client.find_locations(
        zip_code="45202",
        limit=2
    )

    locations = result.get("data", [])

    print("Locations returned:", len(locations))

    if locations:
        print("Locations API: PASSED")
        print("First location:", locations[0].get("name"))
        print("Location ID:", locations[0].get("locationId"))
    else:
        print("No locations returned")

    return locations

def test_products(client, locations):
    print("\n--- Testing products ---")

    if not locations:
        print("Skipping product test: no location available")
        return []

    location_id = locations[0]["locationId"]

    result = client.search_products(
        term="milk",
        location_id=location_id,
        limit=3
    )

    products = result.get("data", [])

    print("Products returned:", len(products))

    if products:
        print("Products API: PASSED")
        print("First product:", products[0].get("description"))
        print("UPC:", products[0].get("upc"))
    else:
        print("No products returned")

    return products

if __name__ == "__main__":
    test_schema()
    test_invalid_schema()
    
    client = test_kroger_client()
    test_client_token(client)
    
    locations = test_locations(client)
    test_products(client, locations)