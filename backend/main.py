import os
from typing import List, Literal
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from rag_engine import RAGEngine

load_dotenv()

limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="Meta Ads Knowledge Assistant API")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

allowed_origins = [
    os.getenv("FRONTEND_URL", "http://localhost:5173"),
    "https://andro-rag.vercel.ap",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

rag_engine = RAGEngine()

class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    history: List[HistoryMessage] = []

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.post("/chat/stream")
@limiter.limit("20/minute")
async def chat_stream(request: Request, body: ChatRequest):
    history_dicts = [m.model_dump() for m in body.history]
    return StreamingResponse(
        rag_engine.stream_answer(body.message, history_dicts),
        media_type="application/x-ndjson"
    )