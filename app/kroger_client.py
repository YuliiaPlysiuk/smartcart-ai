import requests

from app.config import (
    KROGER_CLIENT_ID,
    KROGER_CLIENT_SCOPE,
    KROGER_CLIENT_SECRET,
    KROGER_BASE_URL,

)


class KrogerClient:

    def __init__(self):
        self.base_url = KROGER_BASE_URL
        self.access_token = None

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