"""POST /api/chat (PRD §11, F4) — request/response ปกติ ไม่ผ่าน queue"""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.ai import templates as T
from app.ai.guide import answer
from app.ratelimit import allow

router = APIRouter(prefix="/api", tags=["chat"])
CHAT_LIMIT_PER_MIN = 10


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)]


class Blend(BaseModel):
    # รับเฉพาะรูปแบบ slug — ช่องนี้ถูกใส่ใน system prompt จึงห้ามเป็นข้อความอิสระที่ข้าม masking (รีวิว 2026-10-17)
    top: list[Slug] = Field(default_factory=list, max_length=2)
    heart: list[Slug] = Field(default_factory=list, max_length=2)
    base: list[Slug] = Field(default_factory=list, max_length=1)


class ChatRequest(BaseModel):
    session_id: UUID
    messages: list[Message] = Field(min_length=1, max_length=20)
    current_blend: Blend | None = None

    @field_validator("messages")
    @classmethod
    def last_is_user(cls, v: list[Message]) -> list[Message]:
        if v[-1].role != "user":
            raise ValueError("ข้อความสุดท้ายต้องมาจาก user")
        return v


@router.post("/chat")
async def chat(req: ChatRequest, request: Request) -> dict:
    # ไม่ใช้ dependency get_conn: pipeline เปิด connection สั้นๆ เอง ไม่ถือไว้ระหว่างรอ LLM
    ip = request.client.host if request.client else "unknown"
    if not await allow("chat", ip, CHAT_LIMIT_PER_MIN):
        raise HTTPException(429, detail={"reply_th": T.RATE_LIMITED})
    result = await answer(
        req.session_id, [m.model_dump() for m in req.messages],
        req.current_blend.model_dump() if req.current_blend else None,
    )
    result.pop("debug_rejections", None)  # ข้อความภายในของตัวตรวจ ไม่ส่งถึงลูกค้า
    return result
