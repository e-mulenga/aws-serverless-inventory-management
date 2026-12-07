# Data model

Single table `<project>-<env>-inventory`, key `PK` (string) and `SK` (string), TTL attribute `expiresAt`, stream `NEW_AND_OLD_IMAGES`.

| Item | PK | SK | Attributes |
|---|---|---|---|
| Product | `OWNER#<cognito sub>` | `PRODUCT#<uuid>` | entity, product_id, name, category, price, current_stock, low_stock_threshold, created_at, updated_at |
| Stock movement | `OWNER#<cognito sub>` | `MOVE#<product uuid>#<timestamp>#<uuid>` | entity, movement_id, product_id, change_type (restock or sale), quantity, resulting_stock, timestamp, expiresAt (when retention is on) |

## Access patterns
| Need | Operation |
|---|---|
| List or search a shop's products | Query PK, SK begins with `PRODUCT#`; search and sort in the function |
| One product | GetItem (consistent) |
| Movement history, newest first | Query PK, SK begins with `MOVE#<product>#`, descending, limit 100 |
| Low-stock list and totals | Computed from the product list (at most `max_products` items) |
| Apply a restock or sale | TransactWriteItems: conditional update of the product plus a put of the movement |
| Delete a product | DeleteItem, then query and batch-delete its movements |

No index is needed: every request is scoped to one shop's partition.

## Rules
Names and categories are 1 to 100 characters from an allow-list. Price is between 0 and 10,000,000 with two decimals. Stock and thresholds are whole numbers from 0 to 1,000,000. Quantities are whole numbers from 1. Stock changes only through movements, never through a product update.
