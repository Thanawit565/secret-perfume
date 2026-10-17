"""ค่าคงที่ของสูตร (PRD §7, §17) — ค่าเริ่มต้นสำหรับ demo ให้นักปรุงจริงปรับภายหลัง

แก้ค่าที่นี่ที่เดียว ห้ามฝังตัวเลขเหล่านี้ในโค้ดส่วนอื่น
"""
from dataclasses import dataclass, field
from decimal import Decimal as D
from types import MappingProxyType
from typing import Mapping

TIERS = ("top", "heart", "base")


@dataclass(frozen=True)
class BlendConfig:
    # สัดส่วนแต่ละชั้นในหัวน้ำหอม (§7.2) — รวมต้อง = 1
    tier_share: Mapping[str, D] = field(default_factory=lambda: MappingProxyType({"top": D("0.25"), "heart": D("0.45"), "base": D("0.30")}))
    # จำนวนช่อง (ขั้นต่ำ, สูงสุด) (§7.1)
    slots: Mapping[str, tuple[int, int]] = field(default_factory=lambda: MappingProxyType({"top": (1, 2), "heart": (1, 2), "base": (1, 1)}))
    # ความเข้มข้นหัวน้ำหอมในขวด (แนว EDP) (§7.2)
    concentration: D = D("0.15")
    # longevity ถ่วงกลิ่นฐานหนักขึ้น (§7.4)
    longevity_base_weight: D = D("1.5")
    # ป้ายโทนทั้งสูตร: < -t เย็น, > +t อุ่น (ตัดสิน 2026-10-17)
    tone_threshold: D = D("0.5")
    # ดาว harmony = base + good - clash จำกัด [min, max] (ตัดสิน 2026-10-17)
    harmony_base: int = 3
    harmony_min: int = 1
    harmony_max: int = 5
    # ไซส์ (§F2, §17)
    sizes_ml: Mapping[str, int] = field(default_factory=lambda: MappingProxyType({"trial": 5, "full": 30}))
    # ราคา (บาท) — "ค่าตัวอย่างใน config" ตาม PRD §17 ยังไม่ใช่ราคาขายจริง (demo ไม่เก็บเงิน)
    price_thb: Mapping[str, int] = field(default_factory=lambda: MappingProxyType({"trial": 290, "full": 1290}))
    # ทศนิยมของผลลัพธ์
    pct_places: D = D("0.001")
    ml_places: D = D("0.01")
    metric_places: D = D("0.01")

    def __post_init__(self) -> None:
        if set(self.tier_share) != set(TIERS) or sum(self.tier_share.values()) != D(1):
            raise ValueError("tier_share ต้องมีครบ top/heart/base และรวมได้ 1")
        if not (D(0) < self.concentration <= D(1)):
            raise ValueError("concentration ต้องอยู่ระหว่าง 0 ถึง 1")


DEFAULT = BlendConfig()
