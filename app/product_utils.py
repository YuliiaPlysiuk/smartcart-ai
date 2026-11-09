"""Normalize Kroger Products API search results for retrieval and UI."""


def get_product_image_url(product):
    """Return a front/default Kroger image URL, if the API supplied one."""
    images = product.get("images") or []
    if not isinstance(images, list):
        return None
    sorted_images = sorted(
        (im for im in images if isinstance(im, dict)),
        key=lambda im: (not bool(im.get("default")),
                        str(im.get("perspective", "")).lower() != "front"),
    )
    for image in sorted_images:
        sizes = image.get("sizes") or []
        if not isinstance(sizes, list):
            continue
        preferred = {"large": 0, "medium": 1, "small": 2, "thumbnail": 3}
        sizes = sorted(
            (s for s in sizes if isinstance(s, dict)),
            key=lambda s: preferred.get(str(s.get("size") or s.get("id") or "").lower(), 4)
        )
        for size in sizes:
            url = size.get("url")
            if isinstance(url, str) and url.startswith("https://"):
                return url
    return None


def normalize_product(product):
    items = product.get("items") or []
    item = items[0] if items else {}
    price_info = item.get("price") or {}
    inventory = item.get("inventory") or {}
    fulfillment = item.get("fulfillment") or {}
    temperature = product.get("temperature") or {}
    ratings = product.get("ratingsAndReviews") or {}
    return {
        "product_id": product.get("productId"),
        "upc": product.get("upc"),
        "description": product.get("description"),
        "brand": product.get("brand"),
        "categories": product.get("categories", []),
        "price": price_info.get("regular"),
        "promo_price": price_info.get("promo"),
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
        "image_url": get_product_image_url(product),
        "snapEligible": product.get("snapEligible", False),
        "raw": product,
    }
