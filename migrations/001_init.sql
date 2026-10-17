-- 001_init: ตารางทั้งหมดตาม PRD §6 (v1.1)
-- เพิ่ม CHECK ที่ PRD บรรยายไว้เป็นคอมเมนต์ ให้ฐานข้อมูลกันค่าผิดเองด้วย
-- family: 9 กลุ่ม — เพิ่ม earthy (ตัดสิน 2026-10-17) ผสมกันด้วย '/' เช่น 'woody/earthy'

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE ingredients (
  id              SERIAL PRIMARY KEY,
  slug            TEXT UNIQUE NOT NULL CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  name_th         TEXT NOT NULL,
  name_en         TEXT NOT NULL,
  note_tier       TEXT NOT NULL CHECK (note_tier IN ('top','heart','base')),
  family          TEXT NOT NULL CHECK (family ~ '^(citrus|floral|green|herbal|spicy|woody|resin|sweet|earthy)(/(citrus|floral|green|herbal|spicy|woody|resin|sweet|earthy))*$'),
  tone            SMALLINT NOT NULL CHECK (tone BETWEEN -2 AND 2),
  intensity       SMALLINT NOT NULL CHECK (intensity BETWEEN 1 AND 5),
  longevity       SMALLINT NOT NULL CHECK (longevity BETWEEN 1 AND 5),
  description_th  TEXT NOT NULL,
  plant_info_th   TEXT,
  safety_flags    TEXT[] NOT NULL DEFAULT '{}',
  max_pct         NUMERIC CHECK (max_pct IS NULL OR (max_pct > 0 AND max_pct <= 100)),
  safety_verified BOOLEAN NOT NULL DEFAULT FALSE,
  is_active       BOOLEAN NOT NULL DEFAULT TRUE,
  source_ref      TEXT,
  source_url      TEXT,
  verified_by     TEXT,
  verified_at     TIMESTAMPTZ,
  internal_note   TEXT,                       -- ห้ามส่งเข้า LLM / API สาธารณะ (§21.3)
  embedding       vector(768),                -- มิติยังไม่ยืนยันกับรุ่น embedding จริง (ตรวจตอน M5)
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  -- §19.4: ติดว่าตรวจความปลอดภัยแล้วได้เมื่อมีหลักฐานครบ
  CONSTRAINT safety_verified_needs_evidence CHECK (
    NOT safety_verified OR (max_pct IS NOT NULL AND source_ref IS NOT NULL AND verified_by IS NOT NULL AND verified_at IS NOT NULL)
  )
);

CREATE TABLE ingredient_pairs (
  a_id     INT NOT NULL REFERENCES ingredients(id) ON DELETE CASCADE,
  b_id     INT NOT NULL REFERENCES ingredients(id) ON DELETE CASCADE,
  relation TEXT NOT NULL CHECK (relation IN ('good','clash')),
  note_th  TEXT,
  PRIMARY KEY (a_id, b_id),
  CHECK (a_id < b_id)                         -- เก็บคู่เดียว โค้ดเช็กทั้งสองทิศ
);

CREATE TABLE blends (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  selection    JSONB NOT NULL,
  ratios       JSONB NOT NULL,
  metrics      JSONB NOT NULL,
  perfume_name TEXT,
  mood_text_th TEXT,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE orders (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  blend_id          UUID REFERENCES blends(id),
  size_ml           SMALLINT NOT NULL,
  customer_name     TEXT NOT NULL,
  contact           TEXT NOT NULL,
  amount_thb        NUMERIC NOT NULL,
  status            TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','paid','mixing','shipped')),
  payment_mode      TEXT NOT NULL DEFAULT 'mock' CHECK (payment_mode IN ('mock','promptpay')),
  access_token_hash TEXT NOT NULL,
  delete_after      DATE NOT NULL,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE kb_versions (
  version      TEXT PRIMARY KEY,
  published_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  note         TEXT
);

CREATE TABLE admin_users (
  id            SERIAL PRIMARY KEY,
  email         TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role          TEXT NOT NULL CHECK (role IN ('editor','admin')),
  is_active     BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE chat_logs (
  id             BIGSERIAL PRIMARY KEY,
  session_id     UUID NOT NULL,
  role           TEXT NOT NULL CHECK (role IN ('user','assistant')),
  content_masked TEXT NOT NULL,
  answer_type    TEXT CHECK (answer_type IS NULL OR answer_type IN ('answered','dont_know','out_of_scope','handoff')),
  citations      JSONB,
  kb_version     TEXT,
  model          TEXT,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE consents (
  id             BIGSERIAL PRIMARY KEY,
  subject_ref    TEXT NOT NULL,
  purpose        TEXT NOT NULL CHECK (purpose IN ('order_contact','handoff_contact')),
  notice_version TEXT NOT NULL,
  given_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  withdrawn_at   TIMESTAMPTZ
);

CREATE TABLE handoff_requests (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id  UUID NOT NULL,
  reason      TEXT NOT NULL CHECK (reason IN ('user_request','repeated_unknown','complaint','adverse_reaction','privacy')),
  priority    TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('normal','urgent')),
  contact     TEXT,
  consent_id  BIGINT REFERENCES consents(id),
  status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','closed')),
  assigned_to INT REFERENCES admin_users(id),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  closed_at   TIMESTAMPTZ
);

CREATE TABLE privacy_requests (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  type        TEXT NOT NULL CHECK (type IN ('access','delete','correct','withdraw_consent')),
  contact     TEXT NOT NULL,
  detail      TEXT,
  status      TEXT NOT NULL DEFAULT 'open',
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  resolved_at TIMESTAMPTZ
);

CREATE TABLE audit_log (
  id         BIGSERIAL PRIMARY KEY,
  actor_id   INT REFERENCES admin_users(id),
  action     TEXT NOT NULL,
  target     TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ingredients_embedding_hnsw ON ingredients USING hnsw (embedding vector_cosine_ops);
CREATE INDEX orders_delete_after_idx ON orders (delete_after);
CREATE INDEX chat_logs_created_at_idx ON chat_logs (created_at);
CREATE INDEX chat_logs_session_idx ON chat_logs (session_id);
