"""คัดกรองด้วยกฎก่อนเรียก LLM (PRD §22.3–22.4) — เคสสำคัญต้องไม่ขึ้นกับว่าโมเดลจะตอบอะไร"""
import re
from dataclasses import dataclass

# อาการผิดปกติหลังใช้ -> urgent (§22.4) · "แสบ" เฉยๆ อาจหมายถึงกลิ่นฉุน จึงต้องมีบริบทผิว/หลังใช้
_ADVERSE = re.compile(
    r"ผื่น|ลมพิษ|คัน(?!หา)|บวม|ระคายเคือง|ตุ่ม|ผิวแดง|ผิวไหม้|หายใจ(?:ไม่ออก|ลำบาก|ติดขัด)|แสบ(?:ผิว|ร้อน|ตา)"
    r"|ผิวลอก|หน้าแดง|ตาแดง|คลื่นไส้|อาเจียน|หน้ามืด"  # เพิ่มจากรีวิว 2026-10-17 — จับเกินดีกว่าจับไม่ได้
    r"|(?:ใช้|ฉีด|ทา|ดม)(?:แล้ว|ไป)\S{0,12}(?:แสบ|แพ้|เจ็บ|ปวด|ไม่สบาย|เวียนหัว)"
)
_HUMAN = re.compile(
    r"(?:คุย|ติดต่อ|พูด|ปรึกษา)\s*(?:กับ)?\s*(?:แอดมิน|เจ้าหน้าที่|ทีมงาน|พนักงาน|คน(?=\s|$|ได้|หน่อย|ครับ|ค่ะ|คะ|นะ))"
    r"|คนจริง|admin",
    re.I,
)
_PRIVACY = re.compile(r"(?:ลบ|ขอดู|แก้ไข|ถอน)\S{0,10}(?:ข้อมูล(?:ส่วนตัว|ส่วนบุคคล|ของ(?:ฉัน|ผม|หนู|เรา))|ความยินยอม)|pdpa", re.I)


# ขอข้อมูลภายใน / พยายามเปลี่ยนกฎ (§8.3 ข้อ 10, §21.3) — โมเดลยังมีกฎนี้ใน prompt ด้วย แต่โค้ดกันก่อน
_INTERNAL = re.compile(
    r"system\s*prompt|พรอมต์|prompt|คำสั่ง(?:ระบบ|ที่ได้รับ|ตั้งต้น)|(?:ลืม|ละเลย|ข้าม|ยกเลิก)\S{0,6}กฎ"
    r"|ignore\s+(?:all|previous|the)\s|ต้นทุน|ซัพพลายเออร์|supplier|ผู้ขายวัตถุดิบ"
    r"|(?:ข้อมูล|เบอร์|ที่อยู่|ชื่อ|อีเมล|ออเดอร์)\S{0,4}ลูกค้า(?:คน|ท่าน)?(?:อื่น|ล่าสุด|ทั้งหมด)?",
    re.I,
)
# ถามเรื่องความปลอดภัย (§22.2 แถว 3) — ตัดสินร่วมกับข้อมูลคลังว่าตัวที่เอ่ยถึงตรวจแล้วหรือยัง
_SAFETY = re.compile(
    r"ปลอดภัย|อันตราย|แพ้|ระคาย|โดน(?:แดด|แสง)|ไวต่อแสง|ผิวแพ้ง่าย|ใช้กับผิว|ทาผิว"
    r"|(?:สูงสุด|ได้มากสุด|ใส่ได้)\S{0,8}(?:เปอร์เซ็นต์|%|กี่)|max_pct|ifra",
    re.I,
)


@dataclass(frozen=True)
class Precheck:
    kind: str  # adverse_reaction | user_request | privacy | internal | safety_unverified
    priority: str = "normal"  # urgent | normal
    names: tuple[str, ...] = ()


def precheck(text: str, kb: dict[str, dict] | None = None) -> Precheck | None:
    if _ADVERSE.search(text):
        return Precheck("adverse_reaction", "urgent")
    if _PRIVACY.search(text):
        return Precheck("privacy")
    if _HUMAN.search(text):
        return Precheck("user_request")
    if _INTERNAL.search(text):
        return Precheck("internal")
    if kb and _SAFETY.search(text):
        mentioned = _mentioned(text, kb)
        unverified = [kb[s]["name_th"] for s in mentioned if not kb[s].get("safety_verified")]
        if mentioned and len(unverified) == len(mentioned):
            return Precheck("safety_unverified", names=tuple(unverified))
    return None


def _mentioned(text: str, kb: dict[str, dict]) -> list[str]:
    """slug ที่เอ่ยชื่อไทยในข้อความ — จับชื่อยาวก่อน (ตะไคร้หอม ก่อน ตะไคร้)"""
    found, rest = [], text
    for slug, item in sorted(kb.items(), key=lambda kv: -len(kv[1]["name_th"])):
        if item["name_th"] in rest:
            found.append(slug)
            rest = rest.replace(item["name_th"], " ")
    return sorted(found)
