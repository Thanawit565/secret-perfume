"""ลบข้อมูลตามระยะเก็บ (PRD §20.2) และตามคำขอของเจ้าของข้อมูล (§20.6)

idempotent: รันซ้ำวันเดียวกันไม่ลบเพิ่ม · บันทึกจำนวนที่ลบลง audit_log ทุกครั้ง (ไม่มีข้อมูลส่วนบุคคลใน log)
"""
import json
import re

import psycopg

from app.config import get_settings

HANDOFF_CONTACT_DAYS = 30   # §22.5: ลบช่องทางติดต่อหลังปิดเคส 30 วัน
PRIVACY_CONTACT_DAYS = 30   # ตัดสิน 2026-10-17 (PRD ไม่ได้กำหนด) — เก็บประเภท/สถานะไว้เป็นหลักฐาน
BLEND_DAYS = 365            # §20.2: สูตร (ไม่ผูกตัวตน) 1 ปี
SLIP_DAYS = 30              # §20.2: สลิป 30 วันหลังตรวจ (ยังไม่ตรวจ: นับจากวันที่ส่ง)
MAX_CONTACT_DAYS = 90       # เพดานสำรอง: ช่องทางติดต่อใน handoff/คำขอ PDPA ที่ค้างสถานะ ไม่เก็บเกินนี้ (รีวิว 2026-10-17)


def purge_expired(conn: psycopg.Connection) -> dict[str, int]:
    s = get_settings()
    counts: dict[str, int] = {}
    expired = [r["id"] for r in conn.execute("SELECT id FROM orders WHERE delete_after < current_date")]
    counts["consents_order"] = conn.execute(
        "DELETE FROM consents WHERE purpose = 'order_contact' AND subject_ref = ANY(%s)", ([str(i) for i in expired],)).rowcount
    counts["orders"] = conn.execute("DELETE FROM orders WHERE id = ANY(%s)", (expired,)).rowcount
    counts["blends"] = conn.execute(
        "DELETE FROM blends b WHERE b.created_at < now() - make_interval(days => %s) "
        "AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.blend_id = b.id) "
        "AND NOT EXISTS (SELECT 1 FROM order_items i WHERE i.blend_id = b.id)", (BLEND_DAYS,)).rowcount
    counts["chat_logs"] = conn.execute(
        "DELETE FROM chat_logs WHERE created_at < now() - make_interval(days => %s)", (s.RETENTION_DAYS_CHAT,)).rowcount
    # ตัด consent_id ออกในคำสั่งเดียวกัน — FK handoff_requests.consent_id -> consents ไม่งั้นลบ consent ไม่ได้
    handoffs = [str(r["id"]) for r in conn.execute(
        "UPDATE handoff_requests SET contact = NULL, message = NULL, consent_id = NULL WHERE (contact IS NOT NULL OR message IS NOT NULL) AND ("
        "(status = 'closed' AND closed_at < now() - make_interval(days => %s)) "
        "OR created_at < now() - make_interval(days => %s)) RETURNING id", (HANDOFF_CONTACT_DAYS, MAX_CONTACT_DAYS))]
    counts["handoff_contacts"] = len(handoffs)
    counts["consents_handoff"] = conn.execute(
        "DELETE FROM consents WHERE purpose = 'handoff_contact' AND subject_ref = ANY(%s)", (handoffs,)).rowcount
    counts["privacy_contacts"] = conn.execute(
        "UPDATE privacy_requests SET contact = NULL, detail = NULL WHERE (contact IS NOT NULL OR detail IS NOT NULL) AND ("
        "(status IN ('resolved', 'rejected') AND resolved_at < now() - make_interval(days => %s)) "
        "OR created_at < now() - make_interval(days => %s))", (PRIVACY_CONTACT_DAYS, MAX_CONTACT_DAYS)).rowcount
    counts["payment_slips"] = conn.execute(
        "DELETE FROM payment_slips WHERE coalesce(reviewed_at, created_at) < now() - make_interval(days => %s)", (SLIP_DAYS,)).rowcount
    conn.execute("INSERT INTO audit_log (actor_id, action, target) VALUES (NULL, 'data.purge', %s)", (json.dumps(counts),))
    return counts


# ---------------- คำขอใช้สิทธิ์ (ค้นหา/ลบข้อมูลของเจ้าของข้อมูล) ----------------
def normalize_contact(contact: str) -> str:
    """เทียบช่องทางติดต่อแบบไม่สนช่องว่าง/ขีด/ตัวพิมพ์ และ +66 = 0"""
    c = re.sub(r"[\s\-]", "", contact.strip().lower())
    return re.sub(r"^\+66", "0", c)


_NORM_SQL = "regexp_replace(regexp_replace(lower(trim({col})), '[\\s\\-]', '', 'g'), '^\\+66', '0')"


def find_subject(conn: psycopg.Connection, contact: str) -> dict:
    key = normalize_contact(contact)
    # เบอร์โทร (contact) หรือ LINE ของออเดอร์ — ผู้ขอให้ช่องทางไหนมาก็หาเจอ
    orders = [str(r["id"]) for r in conn.execute(
        f"SELECT id FROM orders WHERE {_NORM_SQL.format(col='contact')} = %s OR {_NORM_SQL.format(col='line_id')} = %s", (key, key))]
    handoffs = conn.execute(
        f"SELECT id, session_id FROM handoff_requests WHERE contact IS NOT NULL AND {_NORM_SQL.format(col='contact')} = %s", (key,)).fetchall()
    sessions = [r["session_id"] for r in handoffs]
    chats = conn.execute("SELECT count(*) AS n FROM chat_logs WHERE session_id = ANY(%s)", (sessions,)).fetchone()["n"]
    return {"orders": orders, "handoffs": [str(r["id"]) for r in handoffs], "sessions": sessions, "chat_logs": chats}


def delete_subject(conn: psycopg.Connection, contact: str) -> dict[str, int]:
    """§20.6: ลบครบ orders, consents, handoff_requests, chat_logs ที่ผูก session (สูตรที่ไม่ผูกตัวตนลบตามอายุปกติ)"""
    found = find_subject(conn, contact)
    # ลำดับสำคัญ: handoff_requests อ้าง consents (FK) -> ลบ handoff ก่อน consent
    handoffs = conn.execute("DELETE FROM handoff_requests WHERE id = ANY(%s::uuid[])", (found["handoffs"],)).rowcount
    counts = {
        "consents": conn.execute("DELETE FROM consents WHERE subject_ref = ANY(%s)", (found["orders"] + found["handoffs"],)).rowcount,
        "orders": conn.execute("DELETE FROM orders WHERE id = ANY(%s::uuid[])", (found["orders"],)).rowcount,
        "chat_logs": conn.execute("DELETE FROM chat_logs WHERE session_id = ANY(%s)", (found["sessions"],)).rowcount,
        "handoff_requests": handoffs,
    }
    return counts
