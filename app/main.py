from fastapi import FastAPI

from app.kroger_client import KrogerClient


app = FastAPI()

kroger = KrogerClient()


@app.get("/")
def root():
    return {
        "message": "SmartCart AI API"
    }


@app.get("/products")
def search_products(
    q: str,
    location_id: str
):
    return kroger.search_products(
        term=q,
        location_id=location_id,
        limit=10
    )