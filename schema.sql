CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY, config JSONB NOT NULL,
  last_attempt TIMESTAMPTZ, last_success TIMESTAMPTZ,
  last_observation TIMESTAMPTZ, next_allowed_at TIMESTAMPTZ,
  status TEXT NOT NULL DEFAULT 'not_connected', error_code TEXT
);
CREATE TABLE IF NOT EXISTS observations (
  id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
  kind TEXT NOT NULL, symbol TEXT NOT NULL, period TEXT NOT NULL,
  observed_at TIMESTAMPTZ NOT NULL, available_at TIMESTAMPTZ NOT NULL,
  retrieved_at TIMESTAMPTZ NOT NULL, payload JSONB NOT NULL,
  point_in_time BOOLEAN NOT NULL, content_hash TEXT NOT NULL,
  UNIQUE(source_id, kind, symbol, period, content_hash)
);
CREATE INDEX IF NOT EXISTS observations_lookup ON observations(kind, symbol, available_at);
CREATE TABLE IF NOT EXISTS collection_runs (
  id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
  started_at TIMESTAMPTZ NOT NULL, finished_at TIMESTAMPTZ,
  status TEXT NOT NULL, requests INTEGER NOT NULL DEFAULT 0,
  inserted INTEGER NOT NULL DEFAULT 0, error_code TEXT
);
CREATE TABLE IF NOT EXISTS feature_snapshots (
  id TEXT PRIMARY KEY, symbol TEXT NOT NULL, week TEXT NOT NULL,
  issued_at TIMESTAMPTZ NOT NULL, entry_date TEXT NOT NULL, exit_date TEXT NOT NULL,
  payload JSONB NOT NULL, evidence_ids JSONB NOT NULL, cap_group TEXT NOT NULL,
  UNIQUE(symbol, week)
);
CREATE TABLE IF NOT EXISTS outcomes (
  snapshot_id TEXT PRIMARY KEY REFERENCES feature_snapshots(id),
  available_at TIMESTAMPTZ NOT NULL, excess DOUBLE PRECISION NOT NULL,
  evidence_ids JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS forecasts (
  id TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL REFERENCES feature_snapshots(id),
  issued_at TIMESTAMPTZ NOT NULL, expires_at TIMESTAMPTZ NOT NULL,
  probability DOUBLE PRECISION, model_scope TEXT NOT NULL,
  reasons JSONB NOT NULL, validation JSONB NOT NULL,
  UNIQUE(snapshot_id), CHECK(probability IS NULL OR (probability >= 0 AND probability <= 1))
);
