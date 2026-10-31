-- The run database (decision D15): one SQLite file in WAL mode with a `runs` table and
-- run-scoped rows. Every run-scoped table names its run, and deleting a run deletes all of
-- its rows (ON DELETE CASCADE). Ids are integers chosen by the engine; text values are the
-- engine's enum values. Applied by `sandbox.runner.db`, which records the version in
-- `schema_meta`. Bump `SCHEMA_VERSION` in db.py whenever this file changes.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    id      INTEGER PRIMARY KEY CHECK (id = 1),
    version INTEGER NOT NULL
);

-- One row per run. last_tick is NULL until the first tick is written.
CREATE TABLE IF NOT EXISTS runs (
    run_id            TEXT PRIMARY KEY CHECK (length(run_id) > 0),
    status            TEXT NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending', 'running', 'complete', 'failed', 'stopped')),
    failure_reason    TEXT CHECK (failure_reason IS NULL OR status IN ('failed', 'stopped')),
    config_json       TEXT NOT NULL,
    config_hash       TEXT NOT NULL,
    seed              INTEGER NOT NULL,
    map_seed          INTEGER NOT NULL,
    map_fingerprint   TEXT NOT NULL,
    code_version      TEXT NOT NULL,
    last_tick         INTEGER CHECK (last_tick IS NULL OR last_tick >= 0),
    final_fingerprint TEXT,
    created_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    -- Stage 3: share of logical decisions lost after D7's last attempt; run flags (an
    -- invalid run, the structured-output fallback); the mind's final fingerprint.
    lost_rate              REAL CHECK (lost_rate IS NULL OR lost_rate BETWEEN 0 AND 1),
    flags_json             TEXT,
    final_mind_fingerprint TEXT
);

-- Setup: the map's places, the population and the disruptions, stored once per run.
CREATE TABLE IF NOT EXISTS places (
    run_id         TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    place_id       INTEGER NOT NULL CHECK (place_id >= 0),
    kind           TEXT NOT NULL CHECK (kind IN ('home', 'work', 'shop', 'civic', 'park')),
    building       INTEGER NOT NULL,
    zone           INTEGER NOT NULL CHECK (zone IN (0, 1, 2)),
    entrances_json TEXT NOT NULL,
    PRIMARY KEY (run_id, place_id)
);

CREATE TABLE IF NOT EXISTS agents (
    run_id        TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    agent_id      INTEGER NOT NULL CHECK (agent_id >= 0),
    respondent_id TEXT NOT NULL,
    code          TEXT NOT NULL,
    zone          INTEGER NOT NULL CHECK (zone IN (0, 1, 2)),
    home_place    INTEGER NOT NULL,
    work_place    INTEGER NOT NULL,
    shops_json    TEXT NOT NULL,
    PRIMARY KEY (run_id, agent_id),
    FOREIGN KEY (run_id, home_place) REFERENCES places (run_id, place_id),
    FOREIGN KEY (run_id, work_place) REFERENCES places (run_id, place_id)
);

CREATE TABLE IF NOT EXISTS disruptions (
    run_id        TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    disruption_id INTEGER NOT NULL CHECK (disruption_id >= 0),
    kind          TEXT NOT NULL CHECK (kind IN ('roadblock', 'road_closure', 'construction')),
    severity      REAL NOT NULL CHECK (severity BETWEEN 0 AND 1),
    start_tick    INTEGER NOT NULL CHECK (start_tick >= 0),
    duration      INTEGER NOT NULL CHECK (duration >= 1),
    tiles_json    TEXT NOT NULL,
    place_id      INTEGER,
    PRIMARY KEY (run_id, disruption_id),
    FOREIGN KEY (run_id, place_id) REFERENCES places (run_id, place_id)
);

-- Per tick, written in one transaction by db.write_tick.
-- place_id is the place the agent ends the tick in; never NULL, since a trip unfinished at
-- the last step is placed at its destination (and marked late). d_distance, d_traffic and
-- d_decision are the burden added this tick by the distance rule, by traffic and by a
-- decision (Stage 3). travelled is 1 when the agent made a trip this tick.
CREATE TABLE IF NOT EXISTS agent_ticks (
    run_id     TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick       INTEGER NOT NULL CHECK (tick >= 0),
    agent_id   INTEGER NOT NULL,
    place_id   INTEGER NOT NULL,
    burden     REAL NOT NULL CHECK (burden BETWEEN 0 AND 1),
    d_distance REAL NOT NULL DEFAULT 0 CHECK (d_distance >= 0),
    d_traffic  REAL NOT NULL DEFAULT 0 CHECK (d_traffic >= 0),
    lost       INTEGER NOT NULL DEFAULT 0 CHECK (lost >= 0),
    waits      INTEGER NOT NULL DEFAULT 0 CHECK (waits >= 0),
    blocked    INTEGER NOT NULL DEFAULT 0 CHECK (blocked >= 0),
    detour     INTEGER NOT NULL DEFAULT 0 CHECK (detour >= 0),
    slow_steps INTEGER NOT NULL DEFAULT 0 CHECK (slow_steps >= 0),
    late       INTEGER NOT NULL DEFAULT 0 CHECK (late IN (0, 1)),
    travelled  INTEGER NOT NULL DEFAULT 0 CHECK (travelled IN (0, 1)),
    d_decision REAL NOT NULL DEFAULT 0 CHECK (d_decision >= 0),
    PRIMARY KEY (run_id, tick, agent_id),
    FOREIGN KEY (run_id, agent_id) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id, place_id) REFERENCES places (run_id, place_id)
);

-- Stimuli reaching an agent: onset, change and end of the leading disruption (D3).
-- delta_raw is the increase before the band clamp; delta_applied is what was charged on
-- the stimulus tick (a decision re-queued under D7 charges the next tick: see
-- decisions.delta_charged and agent_ticks.d_decision).
CREATE TABLE IF NOT EXISTS stimuli (
    run_id        TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick          INTEGER NOT NULL CHECK (tick >= 0),
    agent_id      INTEGER NOT NULL,
    disruption_id INTEGER NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('onset', 'change', 'ended')),
    distance      INTEGER NOT NULL CHECK (distance >= 0),
    band          TEXT NOT NULL,
    delta_raw     REAL NOT NULL CHECK (delta_raw >= 0),
    delta_applied REAL NOT NULL CHECK (delta_applied >= 0),
    PRIMARY KEY (run_id, tick, agent_id, disruption_id, kind),
    FOREIGN KEY (run_id, agent_id) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id, disruption_id)
        REFERENCES disruptions (run_id, disruption_id) ON DELETE CASCADE
);

-- The burden index (D4): 100 x mean burden, overall and per zone.
CREATE TABLE IF NOT EXISTS index_series (
    run_id TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick   INTEGER NOT NULL CHECK (tick >= 0),
    scope  TEXT NOT NULL CHECK (scope IN ('all', 'inner', 'established', 'outer')),
    value  REAL NOT NULL CHECK (value BETWEEN 0 AND 100),
    PRIMARY KEY (run_id, tick, scope)
);

-- Movement frames for one day tick, encoded by sandbox.runner.frames. Night ticks have none.
CREATE TABLE IF NOT EXISTS frames (
    run_id TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick   INTEGER NOT NULL CHECK (tick >= 0),
    blob   BLOB NOT NULL,
    PRIMARY KEY (run_id, tick)
);

-- World state after each tick, for resume. state_json holds full-precision burden.
-- mind_json and mind_fingerprint hold the agents' minds (Stage 3), NULL without decisions.
CREATE TABLE IF NOT EXISTS checkpoints (
    run_id           TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick             INTEGER NOT NULL CHECK (tick >= 0),
    state_json       TEXT NOT NULL,
    fingerprint      TEXT NOT NULL,
    mind_json        TEXT,
    mind_fingerprint TEXT,
    PRIMARY KEY (run_id, tick)
);

-- Stage 3: decisions ---------------------------------------------------------------------

-- One row per model call attempt (D7, D12, D13, D16, token probabilities). attempt 1 is
-- the first call, 2 the same-tick repair, 3 the next-tick re-queue; a re-queued call is
-- keyed by the tick it is made at, with origin_tick the tick that triggered it.
-- delta_raw is the model's own `upset`; delta_clamped is the level after the D16 clamp
-- (bounds x DECAY); delta_charged is the burden actually added (the excess over what the
-- agent was already charged). Only onset and change calls have a burden channel (U1).
-- rule_level and raw_increase are the distance rule's clamped and raw values for the same
-- stimulus, kept for the paired comparison. action and the parsed fields are NULL when the
-- call failed; failure_reason holds the D13 reason (out_of_range is kept with the decision
-- standing). action_top5_json: [[action, probability], ...] at the action token.
-- memory_ids_json is the retrieval log: the ranked memory ids shown in the prompt;
-- targets_json the valid targets the prompt listed, per action (E2 P4 needs them).
CREATE TABLE IF NOT EXISTS decisions (
    run_id           TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick             INTEGER NOT NULL CHECK (tick >= 0),
    agent_id         INTEGER NOT NULL,
    call_kind        TEXT NOT NULL CHECK (call_kind IN ('decide', 'reflect')),
    attempt          INTEGER NOT NULL DEFAULT 1 CHECK (attempt BETWEEN 1 AND 3),
    trigger_kind     TEXT CHECK (trigger_kind IS NULL OR trigger_kind IN
                         ('onset', 'change', 'ended', 'news', 'conversation', 'delay',
                          'routine')),
    origin_tick      INTEGER CHECK (origin_tick IS NULL OR origin_tick >= 0),
    disruption_id    INTEGER,
    burden_channel   INTEGER NOT NULL DEFAULT 0 CHECK (burden_channel IN (0, 1)),
    prompt_hash      TEXT NOT NULL,
    prompt_version   TEXT NOT NULL DEFAULT '',
    raw_reply        TEXT,
    parsed_json      TEXT,
    action           TEXT CHECK (action IS NULL OR action IN
                         ('do_nothing', 'talk_to', 'share_news', 'move_to', 'avoid')),
    target           TEXT,
    utterance        TEXT,
    rationale        TEXT,
    delta_raw        REAL,
    delta_clamped    REAL CHECK (delta_clamped IS NULL OR delta_clamped BETWEEN 0 AND 1),
    delta_charged    REAL CHECK (delta_charged IS NULL OR delta_charged >= 0),
    rule_level       REAL CHECK (rule_level IS NULL OR rule_level >= 0),
    raw_increase     REAL CHECK (raw_increase IS NULL OR raw_increase >= 0),
    failure_reason   TEXT CHECK (failure_reason IS NULL OR failure_reason IN
                         ('parse_error', 'schema_violation', 'invalid_target', 'out_of_range',
                          'empty_rationale', 'garbled_content', 'inconsistent_fields',
                          'provider_error', 'timeout')),
    warnings_json    TEXT,
    memory_ids_json  TEXT,
    targets_json     TEXT,
    action_top5_json TEXT,
    model            TEXT,
    provider_served  TEXT,
    output_mode      TEXT,
    seed             INTEGER,
    tokens_in        INTEGER CHECK (tokens_in IS NULL OR tokens_in >= 0),
    tokens_out       INTEGER CHECK (tokens_out IS NULL OR tokens_out >= 0),
    latency_ms       INTEGER CHECK (latency_ms IS NULL OR latency_ms >= 0),
    cost             REAL CHECK (cost IS NULL OR cost >= 0),
    injected         INTEGER NOT NULL DEFAULT 0 CHECK (injected IN (0, 1)),
    PRIMARY KEY (run_id, tick, agent_id, call_kind, attempt),
    FOREIGN KEY (run_id, agent_id) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE
);

-- Every model reply, keyed for exact replay (D12, with the attempt number). reply is NULL
-- when the call failed before a reply (error_kind says why), so failures replay too.
-- prompt_blob is the zlib-compressed canonical JSON of the messages sent. A missing entry,
-- or a prompt hash that differs, is an error on replay.
CREATE TABLE IF NOT EXISTS replay_log (
    run_id      TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick        INTEGER NOT NULL CHECK (tick >= 0),
    agent_id    INTEGER NOT NULL,
    call_kind   TEXT NOT NULL CHECK (call_kind IN ('decide', 'reflect')),
    attempt     INTEGER NOT NULL DEFAULT 1 CHECK (attempt BETWEEN 1 AND 3),
    prompt_hash TEXT NOT NULL,
    reply       TEXT,
    error_kind  TEXT,
    prompt_blob BLOB,
    CHECK (reply IS NOT NULL OR error_kind IS NOT NULL),
    PRIMARY KEY (run_id, tick, agent_id, call_kind, attempt),
    FOREIGN KEY (run_id, agent_id) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE
);

-- Every trigger an agent had at a tick and what gating did with it (FR-09): served (a
-- call was made), or dropped with a reason (superseded by a higher-priority trigger, over
-- the per-tick cap, debounced). seq numbers an agent's triggers within the tick.
CREATE TABLE IF NOT EXISTS triggers (
    run_id        TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick          INTEGER NOT NULL CHECK (tick >= 0),
    agent_id      INTEGER NOT NULL,
    seq           INTEGER NOT NULL CHECK (seq >= 0),
    kind          TEXT NOT NULL CHECK (kind IN
                      ('onset', 'change', 'ended', 'news', 'conversation', 'delay',
                       'routine')),
    origin_tick   INTEGER NOT NULL CHECK (origin_tick >= 0),
    attempt       INTEGER NOT NULL DEFAULT 1 CHECK (attempt BETWEEN 1 AND 3),
    disruption_id INTEGER,
    source_agent  INTEGER,
    outcome       TEXT NOT NULL CHECK (outcome IN ('served', 'dropped')),
    reason        TEXT,
    PRIMARY KEY (run_id, tick, agent_id, seq),
    FOREIGN KEY (run_id, agent_id) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS memories (
    run_id        TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    memory_id     INTEGER NOT NULL CHECK (memory_id >= 0),
    agent_id      INTEGER NOT NULL,
    tick          INTEGER NOT NULL CHECK (tick >= 0),
    kind          TEXT NOT NULL,
    content       TEXT NOT NULL,
    importance    REAL,
    source_agent  INTEGER,
    disruption_id INTEGER,
    PRIMARY KEY (run_id, memory_id),
    FOREIGN KEY (run_id, agent_id) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id, source_agent) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id, disruption_id)
        REFERENCES disruptions (run_id, disruption_id) ON DELETE CASCADE
);

-- Trust of one agent in another after a tick; only changed values need a row.
CREATE TABLE IF NOT EXISTS trust (
    run_id  TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick    INTEGER NOT NULL CHECK (tick >= 0),
    truster INTEGER NOT NULL,
    trustee INTEGER NOT NULL CHECK (trustee <> truster),
    value   REAL NOT NULL CHECK (value BETWEEN 0 AND 1),
    PRIMARY KEY (run_id, tick, truster, trustee),
    FOREIGN KEY (run_id, truster) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id, trustee) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE
);

-- A name a person gave a run, for the interface only: never part of its config or hash.
CREATE TABLE IF NOT EXISTS run_names (
    run_id TEXT NOT NULL PRIMARY KEY REFERENCES runs (run_id) ON DELETE CASCADE,
    name   TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 80)
);

-- Reads by (run_id, tick) are served by the primary keys above, which start with
-- (run_id, tick) on every per-tick table. These cover the other common lookups.
CREATE INDEX IF NOT EXISTS idx_agent_ticks_agent ON agent_ticks (run_id, agent_id, tick);
CREATE INDEX IF NOT EXISTS idx_stimuli_disruption ON stimuli (run_id, disruption_id, tick);
CREATE INDEX IF NOT EXISTS idx_decisions_agent ON decisions (run_id, agent_id, tick);
CREATE INDEX IF NOT EXISTS idx_triggers_kind ON triggers (run_id, kind, tick);
CREATE INDEX IF NOT EXISTS idx_memories_agent ON memories (run_id, agent_id, tick);
CREATE INDEX IF NOT EXISTS idx_memories_tick ON memories (run_id, tick);
CREATE INDEX IF NOT EXISTS idx_runs_status ON runs (status);
-- Child-side indexes for foreign keys not led by a primary key, so cascades stay fast.
CREATE INDEX IF NOT EXISTS idx_agent_ticks_place ON agent_ticks (run_id, place_id);
CREATE INDEX IF NOT EXISTS idx_agents_home ON agents (run_id, home_place);
CREATE INDEX IF NOT EXISTS idx_agents_work ON agents (run_id, work_place);
CREATE INDEX IF NOT EXISTS idx_disruptions_place ON disruptions (run_id, place_id);
CREATE INDEX IF NOT EXISTS idx_memories_source ON memories (run_id, source_agent);
CREATE INDEX IF NOT EXISTS idx_memories_disruption ON memories (run_id, disruption_id);
CREATE INDEX IF NOT EXISTS idx_trust_trustee ON trust (run_id, trustee);
