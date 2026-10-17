"""PreToolUse (Bash): กฎเหล็ก C1–C5 และ secret ก่อน git add/push

บล็อก (exit 2) เมื่อ:
1. สั่ง CLI ของบริการต้องห้าม C5 (vercel, supabase, gcloud, aws, oci, render) หรือคำสั่งเปิด billing
2. git add ไฟล์ .env / key / pem
3. git push ในขณะที่ไฟล์ที่ track อยู่มี secret จริง (ค่า ไม่ใช่ชื่อตัวแปร)
ต้องการให้ผ่านจริงๆ: ผู้ใช้ต้องอนุมัติ/ปรับ hook เอง
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import block, find_secrets, read_event  # noqa: E402

event = read_event()
cmd = (event.get("tool_input", {}) or {}).get("command", "") or ""
cwd = event.get("cwd") or os.getcwd()

# 1) บริการต้องห้าม (C1, C2, C3, C5) ----------------------------------------------------
banned_cli = re.compile(
    r"(?:^|[;&|(]\s*|\bnpx\s+(?:-y\s+)?|\bnpm\s+(?:i|install)\s+(?:-g\s+)?|\bpip\s+install\s+)"
    r"(vercel|supabase|gcloud|aws|oci)\b",
    re.IGNORECASE,
)
# Render: web service ฟรีใช้ได้ (ตัดสิน 2026-10-17) — ห้ามเฉพาะ Render Postgres (หมดอายุ) และ CLI ที่สร้าง Postgres
m = banned_cli.search(cmd) or re.search(r"\b(render)\s+(?:\S+\s+)*?(?:postgres|psql|db)\b", cmd, re.IGNORECASE)
if m:
    block(
        f"BLOCKED (PRD §3 C5): คำสั่งนี้ใช้ '{m.group(1)}' ซึ่งอยู่ในรายการบริการต้องห้าม "
        "(Vercel Hobby, Supabase Free, Render Postgres, Oracle/GCP/AWS: ห้ามเชิงพาณิชย์ / pause เอง / หมดอายุ / ต้องผูกบัตร)\n"
        "หยุดแล้วถามผู้ใช้ก่อน — ใช้ skill free-tier-guard ตรวจว่ามีทางเลือกที่ไม่ผูกบัตรไหม"
    )
if re.search(r"billing\s+(enable|link|accounts)|enable[-_ ]billing|upgrade[-_ ]plan", cmd, re.IGNORECASE):
    block("BLOCKED (PRD §3 C3): ห้าม Enable billing / upgrade แผนใดๆ — ถามผู้ใช้ก่อน")

# 2) git add ไฟล์ลับ ------------------------------------------------------------------
secret_name = re.compile(r"(^|[\\/\s])\.env(\.(?!example\b)[\w.-]+)?($|\s)|\.(pem|key)($|\s)")
if re.search(r"\bgit\s+add\b", cmd):
    add_part = cmd.split("git add", 1)[1].split("&&")[0].split(";")[0]
    if secret_name.search(add_part):
        block("BLOCKED: ห้าม git add ไฟล์ .env / .pem / .key (secret อยู่ใน .env ที่ gitignore และ HF Secrets เท่านั้น)")
    if re.search(r"(^|\s)(-A|--all|\.)($|\s)", add_part):
        try:
            out = subprocess.run(
                ["git", "status", "--porcelain", "-uall"], cwd=cwd, capture_output=True, text=True, timeout=15
            ).stdout
            risky = [l for l in out.splitlines() if secret_name.search(l[3:])]
            if risky:
                block("BLOCKED: git add ทั้งก้อนจะรวมไฟล์ลับ:\n" + "\n".join(risky) + "\nเพิ่มใน .gitignore ก่อน")
        except Exception:
            pass

# 3) git push: สแกนไฟล์ที่ track อยู่หา secret จริง -------------------------------------------
if re.search(r"\bgit\s+push\b", cmd):
    try:
        files = subprocess.run(
            ["git", "ls-files"], cwd=cwd, capture_output=True, text=True, timeout=15
        )
        if files.returncode == 0:
            hits = []
            for rel in files.stdout.splitlines():
                p = os.path.join(cwd, rel)
                try:
                    if os.path.getsize(p) > 1_000_000:
                        continue
                    with open(p, encoding="utf-8", errors="ignore") as f:
                        found = find_secrets(f.read())
                    if found:
                        hits.append(f"{rel}: {', '.join(sorted(set(found)))}")
                except OSError:
                    continue
            if hits:
                block(
                    "BLOCKED (PRD §21.7): พบ secret จริงในไฟล์ที่ track อยู่ ห้าม push (HF Space สาธารณะ = โค้ดเปิดเผย)\n"
                    + "\n".join(hits)
                    + "\nลบออกจากไฟล์ + จากประวัติ git และ **เปลี่ยน (rotate) key นั้นทันที**"
                )
    except Exception:
        pass  # ไม่ใช่ git repo / ไม่มี git -> ไม่บล็อก
