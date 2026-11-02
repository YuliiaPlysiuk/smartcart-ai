## Kroger Client

`kroger_client.py` provides the interface between SmartCart AI and the Kroger Public APIs. It handles authentication and exposes methods for location search, product search, and cart modification.

### Authentication

The client uses two different OAuth flows because Kroger provides different levels of access depending on the operation.

#### Client Credentials

The client-credentials flow is used for API operations that do not require access to a specific Kroger customer account.

`get_client_token()` requests an application access token using the Kroger client ID and client secret with the `product.compact` scope. The token is then automatically attached to requests made by `_headers()`.

This token is currently used for:

- Searching Kroger locations
- Searching Kroger products

The client automatically requests a client token if one has not already been obtained.

#### User Authorization

Cart modification requires authorization from a Kroger customer. The client therefore also implements the OAuth Authorization Code flow.

`get_authorization_url()` generates the Kroger authorization URL and creates a random OAuth `state` value to protect the redirect flow.

After the user logs into Kroger and approves access, Kroger redirects the browser to the application's callback URL with an authorization code. `exchange_authorization_code()` exchanges this code for a user access token and refresh token.

The user access token is used only for authenticated customer operations such as modifying the cart.

### Token Persistence and Refresh

User OAuth tokens are stored locally in:

```text
.kroger_user_token.json
```

`_save_user_tokens()` saves the user access token, refresh token, and expiration time. `_load_user_tokens()` restores them when a new `KrogerClient` instance is created.

If the user access token expires, `get_user_access_token()` automatically calls `refresh_user_access_token()` to obtain a new one using the saved refresh token. This prevents the user from having to repeat the Kroger login process every time an access token expires.

The local JSON token file is intended for development and should never be committed to Git. A production deployment should store user OAuth credentials securely in a database or secret-storage system.

### Kroger API Methods

The client currently exposes the following API operations.

`find_locations(zip_code, limit)` searches for Kroger locations near a ZIP code.

`search_products(term, location_id, limit)` searches for Kroger products and can use a specific store location so that returned product information is relevant to that location.

Both methods use the application-level client-credentials token.

`add_to_cart(items)` adds selected products to the authenticated user's Kroger cart. Unlike product and location search, this method uses the user OAuth access token through `_user_headers()`. 

### Authentication Flow

```text
Products / Locations
        ↓
Client Credentials
        ↓
Application Access Token
        ↓
Kroger Products and Locations APIs


Cart Access
        ↓
User clicks Connect Kroger
        ↓
Kroger Login / Authorization
        ↓
Authorization Code
        ↓
User Access Token + Refresh Token
        ↓
Kroger Cart API
```

This separation ensures that public product-search operations use application credentials, while actions that modify a customer's cart require explicit authorization from that customer.