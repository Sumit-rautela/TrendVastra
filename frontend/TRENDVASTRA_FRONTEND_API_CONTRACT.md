# TrendVastra Frontend API Contract

This document records the frontend's current request assumptions and lists contracts that still need agreement with the backend and ML teams. It does not establish that any endpoint is implemented or available.

All response examples and any contract details not directly visible in the current frontend source are marked **PROPOSED — backend confirmation required**.

## Frontend architecture

- React pages call feature modules under `src/services/` where an integration exists.
- `src/services/api.js` is the shared fetch wrapper. It reads `VITE_API_URL`, attaches the current `tv-token` as a Bearer token, serializes error responses, handles JSON and multipart requests, and applies a 20-second timeout.
- The current default API origin is `http://localhost:5000`. See `.env.example` for the frontend variable.
- The shared wrapper returns parsed JSON, response text, or `null` for an empty/204 response. Failures throw `ApiError` with `status`, `code`, and `data` fields.
- `src/data/products.js` is the local catalogue used by the current shop and homepage. Product API services are not yet connected to those views. There is no real/mock source toggle yet.
- Cart and wishlist state are browser-local (`tv-cart`, `tv-wishlist`). `cartApi` is not currently called by `CartContext`.
- Authenticated user state is held in memory after a successful auth call. A token, when returned, is held in localStorage. Stored user data is not treated as proof of authentication. `AuthProvider` accepts an optional `sessionValidator(token)` integration, but the app does not configure one because no agreed validation mechanism is documented. Without it, saved tokens cannot restore an authenticated session. A definitive HTTP 401 clears the token; transient validation failures preserve it while leaving the user unauthenticated.
- `src/components/feedback/ApiFeedback.jsx` contains reusable loading, error/retry, empty, skeleton, and sign-in state patterns.

## Existing verified frontend code contracts (backend unverified)

“Verified” here means the paths and payload construction are present in the inspected frontend source only. It is not proof that the backend implements them or accepts the same shapes.

| Feature | Method and path currently used by frontend | Current request assumption | Current response assumption / usage |
| --- | --- | --- | --- |
| Login | `POST /api/auth/login` | JSON serialization of the shared auth form state: `{ name: "", email, password }` (the login form does not render name) | Auth context accepts `{ user }` or `{ token }`; backend must confirm whether the extra empty `name` field is accepted or should be removed by the agreed auth contract. |
| Registration | `POST /api/auth/register` | JSON `{ name, email, password }` | Same auth response assumption. A missing user with a token uses a display name derived from submitted registration data. |
| Product list | `GET /api/products` | Query values passed to `productApi.list(query)` | No connected page currently consumes this service; list response shape is unresolved. |
| Product detail | `GET /api/products/{id}` | ID appended to the path | No connected page currently consumes this service; detail response shape is unresolved. |
| Recommendations | `GET /api/products/recommendations` | No body | No connected page currently consumes this service; response shape is unresolved. |
| Cart read | `GET /api/cart` | No body | Service exists but is not used by cart context; response shape is unresolved. |
| Cart add | `POST /api/cart` | JSON serialization of the supplied item, including available variant fields | Service exists but is not used by cart context; response shape is unresolved. |
| Create order | `POST /api/orders` | JSON `{ items: [{ productId, quantity, size, color }], shippingAddress: { name, phone, email, address, city, state, postalCode } }` | Checkout currently treats any successful HTTP response as confirmation, then clears the local cart. A response object is not inspected. |
| Order history | `GET /api/orders` | No body | The orders page calls `orderApi.list()`. It accepts a bare array or `{ orders: [...] }`; this is a frontend compatibility assumption, not a confirmed contract. Other shapes show an error. |
| Visual search | `POST /api/ml/visual-search` | `multipart/form-data`, field `image` | UI accepts a JSON array or `{ products: [...] }`. Product item shape is assumed to include `id`, `name`, `image`, and numeric `price`. |
| AI stylist | `POST /api/ml/stylist` | JSON `{ prompt }` | UI reads `reply` or `message`, and optionally `products`. These field names are frontend assumptions. |
| Product tags | `POST /api/ml/tags` | `multipart/form-data`, field `image` | UI reads `{ tags: object }` or a plain object of tags. Values are converted to strings for editing. |

### Not currently present in frontend service contracts

No endpoint is assumed for logout, current-user/profile validation, profile update, cart quantity update/remove/clear, wishlist synchronization, order detail, or payment. The browser-only logout clears frontend auth state and token. Do not add endpoint calls until the owning team confirms paths, methods, authentication, and payloads.

## Proposed contracts requiring agreement

The following are **PROPOSED** shapes only. They should be confirmed or replaced by the owning backend team before wiring product pages or expanding the service modules.

### Authentication

- Existing frontend paths: `POST /api/auth/login`, `POST /api/auth/register` (unverified backend availability).
- **PROPOSED response example:** `{ "user": { "id": "…", "name": "…", "email": "…" }, "token": "…" }`.
- Confirm whether auth uses Bearer tokens or cookies, token expiry/refresh behavior, the agreed session-validation mechanism (if any), and the exact login/register response and error formats. The frontend does not add or assume a validation endpoint.
- No logout/profile endpoints are added by this frontend preparation.

### Catalogue

- Existing frontend service paths: `GET /api/products`, `GET /api/products/{id}`, `GET /api/products/recommendations` (unverified).
- Query parameter names for search, category, style, color, min/max price, sort key, page, and page size are **PROPOSED / unresolved**.
- **PROPOSED list response:** `{ "products": [{ "id": "…", "name": "…", "price": 0, "category": "…", "style": "…", "color": "…", "rating": null, "image": "…" }], "total": 0 }`.
- Confirm whether prices are integer minor units or decimal major units, image URL rules, optional fields, pagination, and product variant structure.

### Cart

- Existing frontend service paths: `GET /api/cart`, `POST /api/cart` (unverified and currently unused by the local cart).
- Quantity update, remove, and clear methods are missing. Their paths and methods are deliberately unspecified.
- **PROPOSED line item:** `{ "productId": "…", "quantity": 1, "size": "M", "color": "Black" }`.
- Confirm whether cart identity includes size/color, how server prices are returned, and how the server cart merges with the existing local cart.

### Wishlist

- Current behavior is localStorage only. There is no wishlist service or confirmed backend endpoint.
- If account synchronization is planned, backend team should specify list/add/remove contracts, variant semantics, and merge behavior before an API service is added.

### Orders and checkout

- Existing frontend paths: `POST /api/orders`, `GET /api/orders` (unverified). The order history screen accepts a bare array or `{ orders: [...] }`; confirm the actual response envelope and fields before treating that assumption as a contract.
- Current create-order request assumption is listed in the table above.
- **PROPOSED response:** `{ "order": { "id": "…", "status": "pending", "createdAt": "…", "total": 0, "items": [] } }`.
- Confirm validation/error formats, whether order creation is final before payment, how the frontend distinguishes accepted from failed/pending orders, and order history/detail response fields.
- No payment endpoint or payment processing is defined.

### ML services

- Existing frontend paths are listed above and remain unchanged.
- Image upload uses a browser `FormData` body with field name `image`; the shared wrapper deliberately does not set multipart `Content-Type` so the browser can add its boundary.
- **PROPOSED visual-search response:** `{ "products": [/* catalogue product records */] }`.
- **PROPOSED stylist response:** `{ "reply": "…", "products": [/* catalogue product records */] }`.
- **PROPOSED tags response:** `{ "tags": { "category": "…", "color": "…", "style": "…" } }`.
- Confirm accepted image MIME types and size limits, response envelopes, product record shape, and ML service error format.

## Shared error expectations

The frontend recognizes JSON error fields `message`, `error`, or FastAPI-style `detail`; otherwise it uses a generic HTTP status message. This is client tolerance, not a required backend shape.

**PROPOSED error example:**

```json
{
  "message": "A readable explanation for the user",
  "code": "OPTIONAL_STABLE_ERROR_CODE"
}
```

The fetch wrapper exposes HTTP failures as `ApiError` (`code: HTTP_ERROR`, plus `status` and parsed `data`). Network, timeout, invalid JSON, and caller cancellation failures use `NETWORK_ERROR`, `TIMEOUT`, `INVALID_RESPONSE`, and `ABORTED` respectively. Confirm which status codes indicate expired sessions; the frontend does not silently log out or retry an unauthorized request without an agreed session contract.

## Environment and CORS

- `VITE_API_URL`: frontend-visible API origin, for example `http://localhost:5000`. Vite `VITE_*` variables are bundled into browser code and must not contain secrets.
- The default remains `http://localhost:5000` when unset.
- Backend CORS should allow the exact frontend development/production origins, the methods actually used, and headers `Content-Type`, `Accept`, and `Authorization` when Bearer auth is enabled. Handle preflight `OPTIONS` requests for JSON and authorization headers.
- Browser multipart requests must set their own `Content-Type` boundary. Do not require the frontend to hard-code it.
- Cookie-based auth would require a separately agreed `credentials` policy and matching CORS credential settings; the current wrapper does not send credentials.

## Mock/local data separation

- `src/data/products.js` is the demo/local catalogue source used directly by the UI. It is not a backend response.
- Cart and wishlist are local browser state and are not synchronized across devices/accounts.
- Profile edit UI is a local demo. Orders page requests `orderApi.list()` and renders loading, retryable error, empty, or reusable order-card states; it does not fabricate order records.
- The app does not yet have a `VITE_USE_DEMO_DATA` toggle or a product repository adapter. Introducing API-backed catalogue mode should wait for an agreed product response contract; until then, keep the local dataset visibly and technically separate from API service functions.
- ML screens call the existing ML service methods and show failures; no successful result is synthesized when those requests fail.

## Backend-team questions

1. Which API base URL and deployment environments should the frontend use?
2. Are the auth, product, cart, order, and ML paths in the existing frontend implemented as written?
3. What are the exact success and error response schemas for every existing endpoint?
4. Is authentication Bearer-token or cookie based? How should refresh and current-user validation work?
5. Which product fields, variant fields, currency representation, and image fields are canonical?
6. What cart update/remove/clear and wishlist synchronization capabilities are planned, and what are their confirmed contracts?
7. What does an accepted order response mean before payment, and which order fields should the UI display?
8. What upload limits and response envelopes do the ML services require and return?
9. Which frontend origins, request headers, and methods should be enabled by CORS?

## Connecting the backend later

1. Set `VITE_API_URL` in the frontend environment; do not put secrets in Vite variables.
2. Confirm the existing frontend assumptions with backend/ML owners and update this document with verified contracts.
3. Adjust only the corresponding `src/services/*Api.js` adapter to match confirmed paths and response shapes.
4. Add a catalogue repository/source toggle only after the product response contract is stable; keep `src/data/products.js` as explicit demo data.
5. Wire cart/wishlist/profile/order pages after their confirmed contracts and merge/error behavior are agreed.
6. Verify with a running backend and report frontend build results separately from backend integration results.
