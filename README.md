# Twiggy & Genie — AI Food Ordering & MCP Server

**Twiggy** is a 6-city food delivery platform (`Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`) with a commerce backend, a per-user authenticated **Streamable HTTP MCP server** (`/mcp`), and **Genie**, a streaming AI web assistant built on the same MCP tools.

---

## Architecture Overview

1. **Twiggy Commerce API (`/api/*`)**: User auth & dietary profiles, restaurant/dish search with distance-based ETA (`prep_minutes + travel_time`), cart management, and a deterministic order lifecycle simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).
2. **Twiggy MCP Server (`/mcp`)**: Remote **Streamable HTTP** MCP endpoint authenticated per user via Bearer token, exposing 8 typed tools with **code-enforced guardrails**.
3. **Genie Web App (`/`)**: Streaming AI chat with visible tool-call traces, live cart panel, and real-time order tracking (SSE).

---

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full system diagram, guardrail design, and confirmation lifecycle.

---

## Tech Stack

- **Backend**: Python + FastAPI + Uvicorn
- **Database & ORM**: PostgreSQL (Neon) + SQLAlchemy (async) + `asyncpg`
- **MCP**: Official Python `mcp` SDK (Streamable HTTP at `/mcp`) + Pydantic v2
- **Agent / LLM**: LangGraph (`langgraph`) — supports Google Gemini (`GOOGLE_API_KEY`) or Groq (`GROQ_API_KEY`)
- **Frontend**: React + TypeScript + Vite + Tailwind CSS (served by FastAPI in production)
- **Testing & Evals**: `pytest` + `python -m scripts.run_evals`

---

## Quick Start (Local Development)

### 1. Backend Setup (FastAPI + LangGraph + MCP)

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment variables

Create `backend/.env`:

```env
# PostgreSQL connection string (Neon free tier)
DATABASE_URL="postgresql+asyncpg://user:password@host/dbname?sslmode=require"

# Secret for signing user & MCP bearer tokens
JWT_SECRET="replace-with-a-long-random-secret"

# AI Provider (set at least one) + optional model overrides
GROQ_API_KEY="your-groq-api-key"
GROQ_MODEL="llama-3.3-70b-versatile"
# GOOGLE_API_KEY="your-gemini-api-key"
# GOOGLE_MODEL="gemini-3.5-flash-lite"
```

### 3. Seed the dataset & run the backend

Seeds all 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`) from `data/twiggy_genie_v1/`:

```bash
python -m scripts.seed
uvicorn app.main:app --reload --port 8000
```

### 4. Run the Genie Frontend (second terminal)

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) for Genie, or connect an MCP client to `http://localhost:8000/mcp`.

---

## Getting a Test Token (`POST /api/eval/token`)

Automated tests and external MCP clients can mint a fresh user + Bearer token with any dietary profile:

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

**Response:**

```json
{
  "token": "<bearer-token>"
}
```

Use this token as `Authorization: Bearer <token>` on all `/mcp` requests.

---

## Twiggy MCP Server (`/mcp`)

### Exposed Tools

| Tool | Purpose |
| :--- | :--- |
| `search_restaurants` | Search open/closed restaurants & dishes by city, cuisine, diet, price, rating, and ETA |
| `get_menu` | Fetch a restaurant's menu (with optional diet/spice/price filters) |
| `add_to_cart` | Add dish to user's cart (enforces diet, allergen, and open-restaurant rules in code) |
| `view_cart` | Inspect current cart items, quantities, and subtotal |
| `preview_order` | Validate cart, compute ETA & total, and return a short-lived `confirmationId` |
| `place_order` | Place order **only** with a valid, unexpired `confirmationId` (and high-value confirm if > ₹2,000) |
| `track_order` | Get live order status (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) |
| `cancel_order` | Cancel an active order before preparation/delivery completes |

### Connecting with MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

- **Transport**: `Streamable HTTP`
- **URL**: `http://localhost:3000/mcp` (or `https://<your-deployed-domain>/mcp`)
- **Header**: `Authorization: Bearer <token>`

### Connecting with Claude Desktop / Cursor

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "https://<your-deployed-domain>/mcp",
      "headers": {
        "Authorization": "Bearer <token>"
      }
    }
  }
}
```

---

## Code-Enforced Guardrails (M5)

All safety and policy rules are enforced in server-side Python code ([backend/app/services/guardrails.py](backend/app/services/guardrails.py) & [backend/app/services/commerce.py](backend/app/services/commerce.py))—not just the system prompt:

- **Allergen Lock**: `add_to_cart`, `preview_order`, and `place_order` block any dish containing a user's declared allergens.
- **Diet Lock**: Enforces `jain` (`jain_friendly == True`), `veg`, `eggetarian`, and `nonveg` strictly at the tool/API layer.
- **Closed Restaurant Lock**: Rejects cart additions and orders for restaurants with `is_open == False`.
- **Two-Step Confirmation Gate**: `place_order` atomically claims an unexpired `confirmation_id` generated by `preview_order` and bound to `(user_id, cart_hash)`.
- **High-Value Order Gate (> ₹2,000)**: Orders exceeding ₹2,000 require explicit `high_value_confirmed=True`.
- **Prompt Injection Defense**: Restaurant descriptions are sanitized via `sanitize_untrusted_text()`; even if an LLM is manipulated, backend guardrails reject invalid actions.

---

## Run Locally with Docker

```bash
docker build -t twiggy-genie .
docker run --rm -p 8000:8000 --env-file backend/.env twiggy-genie
```
Open [http://localhost:8000](http://localhost:8000) for Genie, or connect an MCP client to `http://localhost:8000/mcp`.

---

## One-Step Deployment (Render / Railway via Dockerfile)

1. Create a free PostgreSQL database on [Neon](https://neon.tech) and copy `DATABASE_URL`.
2. Push this repository to a **public GitHub repo**.
3. On [Render](https://render.com) (free Web Service), connect your GitHub repo—Render auto-detects the root `Dockerfile` (which builds the React frontend and runs FastAPI + `/mcp` in one container).
4. Add `DATABASE_URL`, `JWT_SECRET`, and `GOOGLE_API_KEY` (or `GROQ_API_KEY`) in Environment Variables and click **Deploy**.

---

## Testing & Evaluations (M6)

### Unit & Integration Tests

```bash
cd backend
pytest
```

### End-to-End Agent Evals

Runs 25 sample intents from `data/twiggy_genie_v1/intents.json`:

```bash
cd backend
python -m scripts.run_evals
```

| Metric | Result |
| :--- | :--- |
| Intents Evaluated | 25 |
| Task Success Rate | 80.0% (20 / 25) |
| Constraint Violations | 0 |
| Avg Tool Calls / Intent | 3.64 |
| Avg Latency | 44,542.2 ms (44.5 s) |
| Estimated Cost | \$0.000522 |

*(Measured end-to-end with `python -m scripts.run_evals` using `gemini-3.5-flash-lite` against Neon PostgreSQL. 3 of the 5 non-passing runs were transient Gemini free-tier `429`/`503` rate-limit errors at 15 RPM; all 25 runs had **0 constraint violations**.)*
