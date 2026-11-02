import json
import os
import secrets
import time
from urllib.parse import urlencode

import requests

TOKEN_FILE = ".kroger_user_token.json"

from app.config import (
    KROGER_CLIENT_ID,
    KROGER_CLIENT_SECRET,
    KROGER_BASE_URL,
    KROGER_REDIRECT_URI,

)


class KrogerClient:
    def __init__(self):
        self.base_url = KROGER_BASE_URL

        # Client-credentials token:
        # used for Products and Locations
        self.access_token = None

        # Authorization-code token:
        # used for the user's cart
        self.user_access_token = None
        self.refresh_token = None
        self.user_token_expires_at = None

        # Used to protect the OAuth redirect
        self.oauth_state = None

        self._load_user_tokens()

    #App auth
    def get_client_token(self):
        url = f"{self.base_url}/connect/oauth2/token"

        data = {
            "grant_type": "client_credentials",
            "scope": "product.compact"
        }


        response = requests.post(
            url,
            auth=(
                KROGER_CLIENT_ID,
                KROGER_CLIENT_SECRET
            ),
            data=data,
            timeout=20
        )

        response.raise_for_status()

        token_data = response.json()

        self.access_token = token_data["access_token"]

        return self.access_token

    def _headers(self):
        if not self.access_token:
            self.get_client_token()

        return {
            "Authorization": f"Bearer {self.access_token}"
        }
        
    # User OAuth
    def get_authorization_url(self):
        self.oauth_state = secrets.token_urlsafe(32)

        params = {
            "client_id": KROGER_CLIENT_ID,
            "redirect_uri": KROGER_REDIRECT_URI,
            "response_type": "code",
            "scope": "cart.basic:write",
            "state": self.oauth_state,
        }

        return (
            f"{self.base_url}/connect/oauth2/authorize?"
            f"{urlencode(params)}"
        )
        
    def exchange_authorization_code(self, code):
        url = f"{self.base_url}/connect/oauth2/token"

        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": KROGER_REDIRECT_URI,
        }

        response = requests.post(
            url,
            auth=(
                KROGER_CLIENT_ID,
                KROGER_CLIENT_SECRET
            ),
            data=data,
            timeout=20
        )

        response.raise_for_status()

        token_data = response.json()

        self._save_user_tokens(token_data)

        return token_data
    
    def _save_user_tokens(self, token_data):
        self.user_access_token = token_data["access_token"]

        if "refresh_token" in token_data:
            self.refresh_token = token_data["refresh_token"]

        expires_in = token_data.get("expires_in", 1800)

        self.user_token_expires_at = (
            time.time() + expires_in - 30
        )

        saved_data = {
            "access_token": self.user_access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.user_token_expires_at,
        }

        with open(TOKEN_FILE, "w") as file:
            json.dump(saved_data, file)
            
    def _load_user_tokens(self):
        if not os.path.exists(TOKEN_FILE):
            return

        with open(TOKEN_FILE, "r") as file:
            token_data = json.load(file)

        self.user_access_token = token_data.get(
            "access_token"
        )

        self.refresh_token = token_data.get(
            "refresh_token"
        )

        self.user_token_expires_at = token_data.get(
            "expires_at"
        )
        
    def refresh_user_access_token(self):
        if not self.refresh_token:
            raise RuntimeError(
                "No refresh token available. "
                "User must authorize Kroger first."
            )

        url = f"{self.base_url}/connect/oauth2/token"

        data = {
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
        }

        response = requests.post(
            url,
            auth=(
                KROGER_CLIENT_ID,
                KROGER_CLIENT_SECRET
            ),
            data=data,
            timeout=20
        )

        response.raise_for_status()

        token_data = response.json()

        # Keep the old refresh token if Kroger
        # does not return a new one.
        if "refresh_token" not in token_data:
            token_data["refresh_token"] = self.refresh_token

        self._save_user_tokens(token_data)

        return self.user_access_token
    
    def get_user_access_token(self):
        if not self.user_access_token:
            if self.refresh_token:
                return self.refresh_user_access_token()

            raise RuntimeError(
                "Kroger account is not authorized."
            )

        if (
            self.user_token_expires_at
            and time.time() >= self.user_token_expires_at
        ):
            return self.refresh_user_access_token()

        return self.user_access_token
        
    # authenticated Kroger customer token    
    def _user_headers(self):
        token = self.get_user_access_token()

        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        
    
    # Kroger API calls    
    def find_locations(self, zip_code, limit=5):

        url = f"{self.base_url}/locations"

        params = {
            "filter.zipCode.near": zip_code,
            "filter.limit": limit
        }

        response = requests.get(
            url,
            headers=self._headers(),
            params=params,
            timeout=20
        )

        response.raise_for_status()

        return response.json()
    
    def search_products(
        self,
        term,
        location_id=None,
        limit=10
    ):

        url = f"{self.base_url}/products"

        params = {
            "filter.term": term,
            "filter.limit": limit
        }

        if location_id:
            params["filter.locationId"] = location_id

        response = requests.get(
            url,
            headers=self._headers(),
            params=params,
            timeout=20
        )

        response.raise_for_status()

        return response.json()
    
    def add_to_cart(self, items):
        url = f"{self.base_url}/cart/add"

        response = requests.put(
            url,
            headers=self._user_headers(),
            json={
                "items": items
            },
            timeout=20
        )

        response.raise_for_status()

        return response.status_code == 204