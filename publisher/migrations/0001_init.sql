CREATE TABLE accounts (
  ig_user_id TEXT PRIMARY KEY,
  token_enc TEXT NOT NULL,
  expires_at TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE posts (
  id TEXT PRIMARY KEY,            -- pub_uid da API (idempotente)
  ig_user_id TEXT NOT NULL,
  media_type TEXT NOT NULL,       -- reels|image|carousel|story
  caption TEXT,
  share_to_feed INTEGER,
  cover_offset_ms INTEGER,
  r2_keys TEXT NOT NULL,          -- JSON
  media_base TEXT NOT NULL,       -- origem pública do worker (o cron não tem request)
  scheduled_at TEXT,              -- UTC ISO; null = já
  status TEXT NOT NULL,           -- pending|processing|published|failed|canceled
  container_id TEXT,
  children_ids TEXT,              -- JSON (carousel)
  published_flag INTEGER NOT NULL DEFAULT 0,  -- media_publish já foi tentado
  attempts INTEGER NOT NULL DEFAULT 0,
  next_attempt_at TEXT,           -- backoff e trava da execução em andamento
  external_id TEXT,
  external_url TEXT,
  error TEXT,
  published_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX posts_status_sched_idx ON posts (status, scheduled_at);
