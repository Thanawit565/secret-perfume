"""ชำระเงินด้วย QR พร้อมเพย์ + สลิป และขนส่ง (ผู้ใช้ตัดสิน 2026-10-18 — โหมด promptpay ตาม PRD §F6)

- payload ตามมาตรฐาน EMVCo (Thai QR) คำนวณด้วยโค้ด ยอดเงินมาจากออเดอร์ฝั่ง server เท่านั้น
- สลิป: ตรวจชนิดไฟล์จาก magic bytes และขนาด ไม่เชื่อ mime ที่ส่งมา · แอดมินตรวจด้วยตา (ไม่มีบริการตรวจสลิปฟรี)
- ขนส่ง: ลิงก์หน้าติดตามของแต่ละเจ้า (ไม่มี API สถานะแบบสด) ตรวจว่าเปิดได้ 2026-10-18
"""
import base64
import binascii
import hashlib
import re

import segno

SLIP_MAX_BYTES = 2 * 1024 * 1024
_MAGIC = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}

# key -> (ชื่อ, ลิงก์ติดตาม หรือ None)
CARRIERS: dict[str, tuple[str, str | None]] = {
    "thaipost": ("ไปรษณีย์ไทย", "https://track.thailandpost.co.th/?trackNumber={no}"),
    "flash": ("Flash Express", "https://www.flashexpress.co.th/fle/tracking?se={no}"),
    "jt": ("J&T Express", "https://www.jtexpress.co.th/service/track?billcode={no}"),
    "kex": ("KEX Express", "https://th.kex-express.com/th/track/?track={no}"),
    "other": ("ขนส่งอื่น", None),
}
TRACKING_RE = re.compile(r"^[A-Za-z0-9-]{6,40}$")


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def crc16(data: str) -> str:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) ตามมาตรฐาน EMVCo"""
    crc = 0xFFFF
    for b in data.encode("ascii"):
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return f"{crc:04X}"


def promptpay_target(promptpay_id: str) -> tuple[str, str]:
    """เบอร์มือถือ 10 หลัก -> (01, 0066xxxxxxxxx) · เลขบัตร/ผู้เสียภาษี 13 หลัก -> (02, ตามเดิม)"""
    digits = re.sub(r"\D", "", promptpay_id)
    if len(digits) == 10 and digits.startswith("0"):
        return "01", "0066" + digits[1:]
    if len(digits) == 13:
        return "02", digits
    raise ValueError("PROMPTPAY_ID ต้องเป็นเบอร์มือถือ 10 หลักหรือเลข 13 หลัก")


def promptpay_payload(promptpay_id: str, amount_thb: float) -> str:
    sub, target = promptpay_target(promptpay_id)
    merchant = _tlv("00", "A000000677010111") + _tlv(sub, target)
    body = (_tlv("00", "01") + _tlv("01", "12")  # 12 = QR ใช้ครั้งเดียว มียอดเงิน
            + _tlv("29", merchant) + _tlv("53", "764") + _tlv("54", f"{amount_thb:.2f}") + _tlv("58", "TH") + "6304")
    return body + crc16(body)


def qr_svg_data_uri(payload: str) -> str:
    return segno.make(payload, error="m", micro=False).svg_data_uri(scale=6, border=2)


def masked_id(promptpay_id: str) -> str:
    d = re.sub(r"\D", "", promptpay_id)
    return f"{d[:3]}-xxx-{d[-4:]}" if len(d) == 10 else f"x-xxxx-xxxxx-{d[-3:-1]}-{d[-1]}"


class SlipError(ValueError):
    pass


def decode_slip(data_b64: str) -> tuple[bytes, str, str]:
    """คืน (bytes, mime, sha256) — ชนิดไฟล์ดูจากเนื้อไฟล์จริง"""
    try:
        raw = base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise SlipError("ไฟล์สลิปเสียหาย ลองแนบใหม่") from e
    if not raw:
        raise SlipError("ไม่พบรูปสลิป")
    if len(raw) > SLIP_MAX_BYTES:
        raise SlipError("รูปสลิปใหญ่เกิน 2 MB")
    mime = next((m for sig, m in _MAGIC.items() if raw.startswith(sig)), None)
    if mime is None:
        raise SlipError("รับเฉพาะรูป JPG หรือ PNG")
    return raw, mime, hashlib.sha256(raw).hexdigest()


def tracking_url(carrier: str | None, tracking_no: str | None) -> str | None:
    if not carrier or not tracking_no or carrier not in CARRIERS:
        return None
    tpl = CARRIERS[carrier][1]
    return tpl.format(no=tracking_no) if tpl else None
