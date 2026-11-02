from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse 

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
    
@app.get("/auth/kroger")
def authorize_kroger():
    url = kroger.get_authorization_url()

    return RedirectResponse(url)


@app.get("/callback")
def kroger_callback(code: str, state: str):
    if state != kroger.oauth_state:
        raise HTTPException(
            status_code=400,
            detail="Invalid OAuth state"
        )

    kroger.exchange_authorization_code(code)

    return {
        "message": "Kroger connected successfully"
    }