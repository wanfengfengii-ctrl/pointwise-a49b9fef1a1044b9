CREATE TABLE IF NOT EXISTS editions (
    edition_id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    notes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id INTEGER PRIMARY KEY,
    initial_edition_id INTEGER NOT NULL REFERENCES editions,
    closed INTEGER NOT NULL DEFAULT 0 CHECK (closed IN (0, 1))
);
CREATE TABLE IF NOT EXISTS clocks (
    session_id INTEGER PRIMARY KEY REFERENCES sessions,
    last_beat INTEGER NOT NULL CHECK (last_beat >= 0)
);
CREATE TABLE IF NOT EXISTS playback (
    session_id INTEGER PRIMARY KEY REFERENCES sessions,
    edition_id INTEGER NOT NULL REFERENCES editions,
    pending TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS beat_inputs (
    sequence INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions,
    beat INTEGER NOT NULL CHECK (beat > 0),
    kind TEXT NOT NULL CHECK (kind IN ('attack', 'release', 'changeover', 'frame'))
);
CREATE INDEX IF NOT EXISTS inputs_by_session ON beat_inputs (session_id, sequence);
CREATE TABLE IF NOT EXISTS changeovers (
    change_id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions,
    edition_id INTEGER NOT NULL REFERENCES editions,
    target_beat INTEGER NOT NULL CHECK (target_beat > 0),
    outcome TEXT NOT NULL DEFAULT 'pending' CHECK (outcome IN ('pending', 'applied', 'rejected')),
    decision_sequence INTEGER UNIQUE REFERENCES beat_inputs,
    effective_edition_id INTEGER REFERENCES editions,
    reason TEXT,
    UNIQUE (session_id, target_beat),
    CHECK ((outcome = 'pending' AND decision_sequence IS NULL AND effective_edition_id IS NULL)
        OR (outcome != 'pending' AND decision_sequence IS NOT NULL AND effective_edition_id IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS change_offers (
    change_id INTEGER PRIMARY KEY REFERENCES changeovers,
    notes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attacks (
    touch_id INTEGER PRIMARY KEY REFERENCES beat_inputs (sequence),
    edition_id INTEGER NOT NULL REFERENCES editions,
    note_id TEXT NOT NULL,
    channel INTEGER NOT NULL CHECK (channel IN (1, 2))
);
CREATE TABLE IF NOT EXISTS voices (
    touch_id INTEGER PRIMARY KEY REFERENCES attacks,
    note TEXT NOT NULL,
    stopped_sequence INTEGER UNIQUE REFERENCES beat_inputs (sequence)
);
CREATE TABLE IF NOT EXISTS releases (
    sequence INTEGER PRIMARY KEY REFERENCES beat_inputs,
    touch_id INTEGER NOT NULL UNIQUE REFERENCES attacks,
    reason TEXT NOT NULL CHECK (reason IN ('manual', 'natural'))
);
CREATE TABLE IF NOT EXISTS frames (
    sequence INTEGER PRIMARY KEY REFERENCES beat_inputs,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    report_id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL UNIQUE REFERENCES sessions,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS duets (
    duet_id INTEGER PRIMARY KEY,
    request_id INTEGER NOT NULL UNIQUE,
    left_session_id INTEGER NOT NULL UNIQUE REFERENCES sessions,
    right_session_id INTEGER NOT NULL UNIQUE REFERENCES sessions,
    left_edition_id INTEGER NOT NULL REFERENCES editions,
    right_edition_id INTEGER NOT NULL REFERENCES editions,
    left_anchor INTEGER NOT NULL CHECK (left_anchor BETWEEN 1 AND 4),
    right_anchor INTEGER NOT NULL CHECK (right_anchor BETWEEN 1 AND 4),
    policy TEXT NOT NULL DEFAULT 'fixed' CHECK (policy IN ('fixed', 'adaptive')),
    schedule TEXT NOT NULL,
    request_params TEXT NOT NULL,
    opening_response TEXT NOT NULL,
    anchor_frame TEXT
);
