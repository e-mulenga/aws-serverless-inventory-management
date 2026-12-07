# API

The web app calls the function directly. The optional HTTP API (`enable_http_api = true`) exposes the same routes to programmatic clients with a Cognito ID token in the `Authorization` header. Throttling is set by `api_throttle_rate` and `api_throttle_burst`.

| Method and path | Purpose | Success |
|---|---|---|
| `GET /api/v1/products?search=` | List products | 200 |
| `POST /api/v1/products` | Add a product (name, category, price, starting_stock, low_stock_threshold) | 201 |
| `GET /api/v1/products/low-stock` | Products at or below their threshold | 200 |
| `GET /api/v1/summary` | Product count, low stock, out of stock, stock value | 200 |
| `GET /api/v1/products/{id}` | One product | 200 |
| `PUT /api/v1/products/{id}` | Change name, category, price or threshold | 200 |
| `DELETE /api/v1/products/{id}` | Delete a product and its movements | 204 |
| `POST /api/v1/products/{id}/restock` | `{"quantity": n}` | 200 |
| `POST /api/v1/products/{id}/sale` | `{"quantity": n}` | 200 |
| `GET /api/v1/products/{id}/history` | Movements, newest first | 200 |

Errors return `{"error": "message"}`: 400 malformed request, 401 identity rejected, 404 not found (including another shop's product), 409 concurrent update (retry), 422 rule broken, 500 unexpected. Responses carry `Cache-Control: no-store` and no CORS headers.
