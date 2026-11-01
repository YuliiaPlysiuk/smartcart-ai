def normalize_product(product):
    items = product.get("items", [])
    item = items[0] if items else {}

    price_info = item.get("price", {})
    inventory = item.get("inventory", {})
    fulfillment = item.get("fulfillment", {})

    temperature = product.get("temperature", {})
    ratings = product.get("ratingsAndReviews", {})

    return {
        "product_id": product.get("productId"),
        "upc": product.get("upc"),
        "description": product.get("description"),
        "brand": product.get("brand"),
        "categories": product.get("categories", []),

        "price": price_info.get("regular"),
        "size": item.get("size"),
        "soldBy": item.get("soldBy"),

        "stock_level": inventory.get("stockLevel"),
        "fulfillment": fulfillment,

        "temperature": temperature.get("indicator"),
        "refrigerated": temperature.get("indicator") == "Refrigerated",

        "average_rating": ratings.get("averageOverallRating"),
        "review_count": ratings.get("totalReviewCount"),

        "allergens": product.get("allergens", []),
        "allergens_description": product.get("allergensDescription"),
        "snapEligible": product.get("snapEligible", False),
        "raw": product
    }