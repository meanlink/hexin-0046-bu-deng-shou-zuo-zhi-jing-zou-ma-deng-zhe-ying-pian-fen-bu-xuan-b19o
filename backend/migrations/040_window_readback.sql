CREATE TABLE window_readbacks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    arrangement_id bigint NOT NULL REFERENCES shade_arrangements(id),
    reader_id bigint NOT NULL REFERENCES users(id),
    observed double precision[] NOT NULL CHECK (cardinality(observed)=12),
    discrepancy double precision NOT NULL CHECK (discrepancy >= 0),
    failed_windows integer[] NOT NULL,
    state text NOT NULL CHECK (state IN ('reposition','accepted')),
    checked_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX one_accepted_shade_read ON window_readbacks(arrangement_id) WHERE state='accepted';
