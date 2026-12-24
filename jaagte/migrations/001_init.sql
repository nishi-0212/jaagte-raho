CREATE TABLE sites (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name              text NOT NULL,
    url               text NOT NULL,
    interval_seconds  integer NOT NULL CHECK (interval_seconds > 0),
    timeout_seconds   double precision NOT NULL CHECK (timeout_seconds > 0),
    fail_threshold    integer NOT NULL DEFAULT 3 CHECK (fail_threshold > 0),
    recover_threshold integer NOT NULL DEFAULT 2 CHECK (recover_threshold > 0),
    enabled           boolean NOT NULL DEFAULT true,

    -- What the watchman currently believes.
    status            text NOT NULL DEFAULT 'unknown' CHECK (status IN ('unknown', 'up', 'down')),
    streak            integer NOT NULL DEFAULT 0,
    streak_started_at timestamptz,
    last_checked_at   timestamptz,
    -- Goes up on every recorded check and every edit. A result is accepted only if
    -- the number has not moved since that check began.
    seq               bigint NOT NULL DEFAULT 0,

    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE checks (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     bigint NOT NULL REFERENCES sites ON DELETE CASCADE,
    checked_at  timestamptz NOT NULL,
    ok          boolean NOT NULL,
    status_code integer,
    latency_ms  integer NOT NULL,
    error       text
);
CREATE INDEX checks_by_site ON checks (site_id, checked_at DESC);
CREATE INDEX checks_by_time ON checks (checked_at);

-- One row per site per UTC day, so the status page never scans raw checks.
CREATE TABLE daily_stats (
    site_id bigint NOT NULL REFERENCES sites ON DELETE CASCADE,
    day     date NOT NULL,
    good    integer NOT NULL DEFAULT 0,
    total   integer NOT NULL DEFAULT 0,
    PRIMARY KEY (site_id, day)
);

CREATE TABLE incidents (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id    bigint NOT NULL REFERENCES sites ON DELETE CASCADE,
    started_at timestamptz NOT NULL,
    ended_at   timestamptz,
    end_reason text CHECK (end_reason IN ('recovered', 'paused')),
    cause      text
);
-- A site can have only one open incident.
CREATE UNIQUE INDEX one_open_incident ON incidents (site_id) WHERE ended_at IS NULL;
CREATE INDEX incidents_by_site ON incidents (site_id, started_at DESC);

-- The outbox: rows are written in the same transaction as the state change.
CREATE TABLE alerts (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    incident_id     bigint NOT NULL REFERENCES incidents ON DELETE CASCADE,
    kind            text NOT NULL CHECK (kind IN ('down', 'up')),
    channel         text NOT NULL,
    subject         text NOT NULL,
    body            text NOT NULL,
    status          text NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'sending', 'sent', 'failed')),
    attempts        integer NOT NULL DEFAULT 0,
    -- pending: earliest time to try. sending: when the claim expires.
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    sent_at         timestamptz,
    last_error      text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    -- One "down" and one "up" per outage per channel, whatever the code does.
    UNIQUE (incident_id, kind, channel)
);
CREATE INDEX alerts_open ON alerts (next_attempt_at) WHERE status IN ('pending', 'sending');
