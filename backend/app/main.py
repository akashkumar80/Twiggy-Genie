from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.commerce import router as commerce_router
from app.mcp.server import create_mcp_asgi_app, mcp_server

mcp_asgi_app = create_mcp_asgi_app()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy & Genie API",
    version="1.0.0",
    description="Twiggy Commerce API, MCP Server, and Genie Agent",
    lifespan=lifespan,
)


@app.middleware("http")
async def normalize_mcp_path(request: Request, call_next):
    if request.scope.get("path") == "/mcp":
        request.scope["path"] = "/mcp/"
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(chat_router)
app.mount("/mcp", mcp_asgi_app)


@app.get("/health")
async def health():
    return {"status": "ok"}


_frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")
