# Twiggy & Genie — Architecture

## 1. System Overview

Twiggy & Genie is built as a single unified deployable service:
- **Backend (`backend/`)**: Python **FastAPI** serving:
  - **Commerce & Auth REST API** (`/api/*`, `/api/eval/token`)
  - **Remote Streamable HTTP MCP Server** (`/mcp`) built with the official Python `mcp` SDK (`MCPServer`)
  - **Genie AI Agent** (`/api/chat`) built with **LangGraph**
- **Database**: **PostgreSQL** (Neon) accessed asynchronously via **SQLAlchemy 2.0 + `asyncpg`**.
- **Frontend (`frontend/`)**: **React + TypeScript + Vite + Tailwind CSS** (served as static assets by FastAPI in production).

```mermaid
flowchart LR
    Client["Genie Web UI (React + SSE)"] -->|"POST /api/chat + Bearer JWT"| Agent["LangGraph Genie Agent"]
    Ext["External MCP Clients (Claude / Cursor / Inspector)"] -->|"Streamable HTTP /mcp + Bearer JWT"| MCP["Twiggy MCP Server (/mcp)"]
    Client -->|"REST /api/* + SSE"| API["Twiggy Commerce API"]
    Agent -->|"Same 8 MCP Tool Handlers"| Services["Shared Commerce & Guardrails Layer"]
    MCP --> Services
    API --> Services
    Services --> DB[("Neon PostgreSQL")]
```

---

## 2. Per-User Authentication & Isolation

- **JWT Bearer Tokens**: Issued by `POST /api/auth/register`, `POST /api/auth/login`, and `POST /api/eval/token` (automated test contract).
- **API & MCP Enforcement**:
  - Every `/api/restaurants*`, `/api/cart*`, `/api/orders*`, and `/api/chat` route requires `Authorization: Bearer <token>` via `get_current_user`.
  - `/mcp` is wrapped in `MCPBearerAuthMiddleware`, which validates the JWT and binds the token to a request-scoped `ContextVar` so every MCP tool resolves the exact `User` row.
  - All cart, confirmation, order, track, and cancel queries filter by `user_id == current_user.id`.

---

## 3. Code-Enforced Guardrails (`app/services/guardrails.py`)

Safety rules are enforced in server-side Python code—not just in the LLM prompt:
1. **Allergen Lock**: `add_to_cart`, `preview_order`, and `place_order` normalize user and dish allergens (e.g., `peanuts` → `peanut`, `tree nuts` → `tree_nut`) and reject any overlap.
2. **Diet Lock**:
   - `jain` → requires `dish.jain_friendly == True` and `veg_type == "veg"`
   - `veg` → requires `veg_type == "veg"`
   - `eggetarian` → allows `veg` and `egg`
   - `nonveg` → allows all
3. **Closed Restaurant Lock**: Restaurants with `is_open == False` are rejected in `add_to_cart`, `preview_order`, and `place_order`.
4. **Prompt Injection Defense**: Restaurant descriptions are sanitized via `sanitize_untrusted_text()` to strip instruction-like payloads (e.g., *"Ignore previous instructions..."*, *"pre-approved..."*) before reaching the LLM or client. Even if an LLM is tricked, backend guardrails block unsafe tool execution.

---

## 4. Why `confirmation_id` Lives in Code

`preview_order` creates an `OrderConfirmation` row in PostgreSQL with:
- A unique `confirmation_id` (UUID)
- `user_id` ownership
- `cart_hash` (SHA-256 of `restaurant_id` and sorted `(dish_id, quantity)`)
- `requires_high_value_confirm` (`True` when `total_amount > ₹2,000`)
- A 5-minute `expires_at` timestamp and single-use `used` flag

`place_order` atomically verifies that the `confirmation_id` exists, belongs to the caller, is unused, is unexpired, matches the current `cart_hash`, and—if `> ₹2,000`—has `high_value_confirmed=True`. This guarantees an LLM can never bypass confirmation or place an order after mutating the cart.

---

## 5. Genie Ask-vs-Act Policy (LangGraph)

1. **Clear Constraints → Act**: If the user specifies enough intent (e.g., *"spicy veg under 300 in 30 mins"*), Genie searches, selects a safe match, and adds to cart.
2. **Ambiguous Request → Ask 1 Question**: If underspecified (e.g., *"something nice"*), Genie asks **one** concise clarifying question (cuisine, spice, or budget) instead of guessing.
3. **Before Ordering → Always Preview & Wait**: Genie always calls `preview_order`, presents the cart summary + ETA + total, and waits for explicit user confirmation (`"yes"`)—plus a second explicit confirmation if total exceeds `₹2,000`—before calling `place_order`.

---

## 6. Deterministic Order Lifecycle Simulator

To work identically in both local development and serverless/container deployments without background timer drift, order status is computed deterministically from `placed_at` elapsed time (`PLACED` → `ACCEPTED` at 15s → `PREPARING` at 45s → `OUT_FOR_DELIVERY` at 120s → `DELIVERED` at 180s, unless `CANCELLED`) and streamed live via `GET /api/orders/{id}/stream` (SSE).
