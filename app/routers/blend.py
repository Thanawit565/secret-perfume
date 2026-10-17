"""POST /api/blend/validate (PRD §11, F2/F3) — เรียกทุกครั้งที่สูตรเปลี่ยน"""
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.db import get_conn
from app.engine.config import DEFAULT
from app.engine.repo import load_for
from app.engine.rules import BlendError, evaluate

router = APIRouter(prefix="/api/blend", tags=["blend"])


class Selection(BaseModel):
    top: list[str] = Field(default_factory=list, max_length=10)
    heart: list[str] = Field(default_factory=list, max_length=10)
    base: list[str] = Field(default_factory=list, max_length=10)


class ValidateRequest(BaseModel):
    selection: Selection
    size: Literal["trial", "full"] | None = None


@router.post("/validate")
def validate(req: ValidateRequest, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    sel = req.selection.model_dump()
    kb, pairs = load_for(conn, [s for v in sel.values() for s in v])
    try:
        return evaluate(sel, kb, pairs, DEFAULT, size_ml=DEFAULT.sizes_ml[req.size] if req.size else None)
    except BlendError as e:
        raise HTTPException(status_code=422, detail={"errors": e.errors}) from e


@router.get("/config")
def config() -> dict:
    """ค่าที่หน้า Builder ต้องรู้ (จำนวนช่อง/ไซส์) — มาจาก config เดียวกับ engine"""
    return {
        "slots": {t: {"min": lo, "max": hi} for t, (lo, hi) in DEFAULT.slots.items()},
        "sizes_ml": dict(DEFAULT.sizes_ml),
        "price_thb": dict(DEFAULT.price_thb),
    }
