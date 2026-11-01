from app.kroger_client import KrogerClient
from app.product_utils import normalize_product


client = KrogerClient()


# 1. Test authentication
token = client.get_client_token()

print("Authentication successful!")
print()


# 2. Find stores
locations = client.find_locations("45202")

print("LOCATIONS")

for store in locations.get("data", []):
    print(
        store.get("locationId"),
        store.get("name")
    )

print()


# 3. Choose the first store
stores = locations.get("data", [])

if not stores:
    raise RuntimeError("No stores found.")

location_id = stores[0]["locationId"]

print("Using location:", location_id)
print()


# 4. Search products
products = client.search_products(
    term="milk",
    location_id=location_id,
    limit=5
)

print("PRODUCTS")

normalized = [
    normalize_product(p)
    for p in products.get("data", [])
]

for product in normalized:
    print(product)