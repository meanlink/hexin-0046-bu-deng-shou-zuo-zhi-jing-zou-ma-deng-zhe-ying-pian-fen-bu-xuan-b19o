CREATE TABLE readback_segments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    arrangement_id bigint NOT NULL REFERENCES shade_arrangements(id),
    reader_id bigint NOT NULL REFERENCES users(id),
    client_key text NOT NULL,
    monitor_window integer NOT NULL,
    cells integer[] NOT NULL CHECK (cardinality(cells) > 0),
    observed double precision[] NOT NULL CHECK (cardinality(observed) = cardinality(cells)),
    measured_at timestamptz[] NOT NULL CHECK (cardinality(measured_at) = cardinality(cells)),
    window_start double precision NOT NULL CHECK (window_start > 0),
    window_start_at timestamptz NOT NULL,
    window_end double precision NOT NULL CHECK (window_end > 0),
    window_end_at timestamptz NOT NULL,
    corrected double precision[] NOT NULL CHECK (cardinality(corrected) = cardinality(cells)),
    supersedes bigint REFERENCES readback_segments(id),
    superseded_by bigint REFERENCES readback_segments(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (arrangement_id, client_key)
);

ALTER TABLE window_readbacks
    ADD COLUMN corrected double precision[] CHECK (corrected IS NULL OR cardinality(corrected) = 12),
    ADD COLUMN segments bigint[] NOT NULL DEFAULT '{}';
