"""Embedded production schema for the SQLite save format."""

SCHEMA_SQL = r"""
-- SQLite save schema version 1.
PRAGMA application_id = 0x41474C53;
PRAGMA user_version = 1;

CREATE TABLE commits (
    commit_id TEXT PRIMARY KEY,
    parent_commit_id TEXT REFERENCES commits(commit_id),
    logical_revision TEXT NOT NULL UNIQUE CHECK (
        length(logical_revision) BETWEEN 1 AND 20
        AND logical_revision NOT GLOB '*[^0-9]*'
        AND (logical_revision = '0' OR substr(logical_revision, 1, 1) != '0')
        AND (length(logical_revision) < 20 OR logical_revision <= '18446744073709551615')
    ),
    source_kind TEXT NOT NULL CHECK (source_kind IN ('legacy_import', 'mutation')),
    logical_digest TEXT NOT NULL CHECK (length(logical_digest) = 64),
    response_digest TEXT CHECK (response_digest IS NULL OR length(response_digest) = 64)
) STRICT;

CREATE TABLE save_meta (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    storage_format INTEGER NOT NULL CHECK (storage_format = 8),
    logical_state_format INTEGER NOT NULL CHECK (logical_state_format = 7),
    save_id TEXT NOT NULL,
    session_config_sha256 TEXT NOT NULL CHECK (length(session_config_sha256) = 64),
    seed_sha256 TEXT NOT NULL CHECK (length(seed_sha256) = 64),
    content_config_sha256 TEXT NOT NULL CHECK (length(content_config_sha256) = 64),
    current_commit_id TEXT NOT NULL REFERENCES commits(commit_id),
    maintenance_generation INTEGER NOT NULL DEFAULT 0 CHECK (maintenance_generation >= 0)
) STRICT;

CREATE TABLE current_fields (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    commit_id TEXT NOT NULL REFERENCES commits(commit_id),
    canonical_payload BLOB NOT NULL,
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64)
) STRICT;

CREATE TABLE domain_states (
    domain TEXT PRIMARY KEY,
    codec_version INTEGER NOT NULL CHECK (codec_version > 0),
    ruleset_id TEXT NOT NULL,
    commit_id TEXT NOT NULL REFERENCES commits(commit_id),
    context_sha256 TEXT NOT NULL CHECK (length(context_sha256) = 64),
    frontier_payload BLOB NOT NULL,
    payload BLOB NOT NULL,
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64)
) STRICT;

CREATE TABLE stream_heads (
    stream TEXT PRIMARY KEY CHECK (stream IN ('role', 'daily', 'seven', 'monthly', 'settings', 'login')),
    record_count INTEGER NOT NULL CHECK (record_count >= 0),
    chain_head TEXT NOT NULL CHECK (length(chain_head) = 64),
    commit_id TEXT NOT NULL REFERENCES commits(commit_id)
) STRICT;

CREATE TABLE cold_blocks (
    block_id TEXT PRIMARY KEY CHECK (length(block_id) = 64),
    codec TEXT NOT NULL CHECK (codec IN ('raw-v1', 'zlib-v1')),
    record_count INTEGER NOT NULL CHECK (record_count BETWEEN 1 AND 64),
    raw_bytes INTEGER NOT NULL CHECK (raw_bytes BETWEEN 1 AND 1048576),
    raw_sha256 TEXT NOT NULL CHECK (length(raw_sha256) = 64),
    packed_sha256 TEXT NOT NULL CHECK (length(packed_sha256) = 64),
    payload BLOB NOT NULL CHECK (length(payload) BETWEEN 1 AND 1114112)
) STRICT;

CREATE TABLE journal_records (
    global_seq INTEGER PRIMARY KEY CHECK (global_seq > 0),
    stream TEXT NOT NULL REFERENCES stream_heads(stream),
    stream_seq INTEGER NOT NULL CHECK (stream_seq > 0),
    commit_id TEXT NOT NULL REFERENCES commits(commit_id),
    kind TEXT NOT NULL,
    source_timestamp INTEGER CHECK (source_timestamp IS NULL OR source_timestamp >= 0),
    logical_day TEXT,
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
    payload_raw_bytes INTEGER NOT NULL CHECK (payload_raw_bytes BETWEEN 1 AND 1048576),
    hot_payload BLOB,
    effect_payload BLOB,
    effect_sha256 TEXT,
    block_id TEXT REFERENCES cold_blocks(block_id),
    block_offset INTEGER,
    UNIQUE (stream, stream_seq),
    UNIQUE (block_id, block_offset),
    CHECK ((effect_payload IS NULL AND effect_sha256 IS NULL)
        OR (effect_payload IS NOT NULL AND effect_sha256 IS NOT NULL AND length(effect_sha256) = 64)),
    CHECK (
        (hot_payload IS NOT NULL AND block_id IS NULL AND block_offset IS NULL)
        OR (hot_payload IS NULL AND block_id IS NOT NULL
            AND block_offset IS NOT NULL AND block_offset >= 0)
    )
) STRICT;

CREATE INDEX journal_kind ON journal_records(stream, kind, stream_seq);
CREATE INDEX journal_day ON journal_records(stream, logical_day, stream_seq);
CREATE INDEX journal_hot ON journal_records(stream, stream_seq) WHERE hot_payload IS NOT NULL;

CREATE TRIGGER journal_header_immutable
BEFORE UPDATE OF global_seq, stream, stream_seq, commit_id, kind, source_timestamp,
    logical_day, payload_sha256, payload_raw_bytes, effect_payload, effect_sha256 ON journal_records
BEGIN
    SELECT RAISE(ABORT, 'journal-header-immutable');
END;

CREATE TRIGGER mutation_effect_required BEFORE INSERT ON journal_records
WHEN (SELECT source_kind FROM commits WHERE commit_id = NEW.commit_id) = 'mutation'
    AND NEW.effect_payload IS NULL
BEGIN
    SELECT RAISE(ABORT, 'mutation-effect-required');
END;

CREATE TRIGGER journal_no_delete BEFORE DELETE ON journal_records
BEGIN
    SELECT RAISE(ABORT, 'journal-records-permanent');
END;

CREATE TABLE claim_receipts (
    receipt_key TEXT PRIMARY KEY,
    family TEXT NOT NULL,
    input_sha256 TEXT NOT NULL CHECK (length(input_sha256) = 64),
    source_seq INTEGER REFERENCES journal_records(global_seq),
    origin TEXT NOT NULL CHECK (origin IN ('legacy_state', 'legacy_seed', 'mutation')),
    result_payload BLOB NOT NULL,
    CHECK (origin != 'mutation' OR source_seq IS NOT NULL)
) STRICT;

CREATE TRIGGER receipt_no_delete BEFORE DELETE ON claim_receipts
BEGIN
    SELECT RAISE(ABORT, 'claim-receipts-permanent');
END;

CREATE TRIGGER receipt_immutable BEFORE UPDATE ON claim_receipts
BEGIN
    SELECT RAISE(ABORT, 'claim-receipts-immutable');
END;

CREATE TRIGGER commit_immutable BEFORE UPDATE ON commits
BEGIN
    SELECT RAISE(ABORT, 'commit-immutable');
END;

CREATE TRIGGER commit_no_delete BEFORE DELETE ON commits
BEGIN
    SELECT RAISE(ABORT, 'commits-permanent');
END;

CREATE TABLE projection_checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    commit_id TEXT NOT NULL REFERENCES commits(commit_id),
    format_version INTEGER NOT NULL CHECK (format_version = 1),
    context_sha256 TEXT NOT NULL CHECK (length(context_sha256) = 64),
    frontier_payload BLOB NOT NULL,
    codec_manifest BLOB NOT NULL,
    payload BLOB NOT NULL,
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
    validation_policy TEXT NOT NULL CHECK (validation_policy = 'versioned-state-and-tail-v1')
) STRICT;

CREATE TRIGGER checkpoint_immutable BEFORE UPDATE ON projection_checkpoints
BEGIN
    SELECT RAISE(ABORT, 'projection-checkpoint-immutable');
END;

CREATE TRIGGER checkpoint_no_delete BEFORE DELETE ON projection_checkpoints
BEGIN
    SELECT RAISE(ABORT, 'projection-checkpoint-permanent');
END;

CREATE TABLE legacy_imports (
    source_sha256 TEXT PRIMARY KEY CHECK (length(source_sha256) = 64),
    source_format INTEGER NOT NULL CHECK (source_format BETWEEN 1 AND 7),
    commit_id TEXT NOT NULL REFERENCES commits(commit_id),
    original_json BLOB NOT NULL,
    normalized_sha256 TEXT NOT NULL CHECK (length(normalized_sha256) = 64),
    replay_sha256 TEXT NOT NULL CHECK (length(replay_sha256) = 64)
) STRICT;

CREATE TABLE schema_migrations (
    to_version INTEGER PRIMARY KEY CHECK (to_version > 0),
    from_version INTEGER NOT NULL CHECK (from_version >= 0 AND from_version < to_version),
    definition_sha256 TEXT NOT NULL CHECK (length(definition_sha256) = 64),
    before_semantic_sha256 TEXT NOT NULL CHECK (length(before_semantic_sha256) = 64),
    after_semantic_sha256 TEXT NOT NULL CHECK (length(after_semantic_sha256) = 64)
) STRICT;

CREATE TABLE index_namespaces (namespace TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('map','set')), item_count INTEGER NOT NULL CHECK (item_count>=0)) STRICT;
CREATE TABLE index_entries (namespace TEXT NOT NULL REFERENCES index_namespaces(namespace), item_key TEXT NOT NULL, value_payload BLOB NOT NULL, PRIMARY KEY(namespace,item_key)) STRICT;
CREATE TABLE import_state (singleton INTEGER PRIMARY KEY CHECK(singleton=1), sealed INTEGER NOT NULL CHECK(sealed IN (0,1))) STRICT;

"""
