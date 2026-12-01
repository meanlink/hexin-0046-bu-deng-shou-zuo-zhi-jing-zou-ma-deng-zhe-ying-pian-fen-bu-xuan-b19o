CREATE TABLE paper_scenes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rotor_id bigint NOT NULL REFERENCES lantern_rotors(id),
    code text NOT NULL UNIQUE,
    base_light double precision[] NOT NULL CHECK (cardinality(base_light)=12),
    target_light double precision[] NOT NULL CHECK (cardinality(target_light)=12),
    bright_windows integer[] NOT NULL CHECK (cardinality(bright_windows)>0),
    state text NOT NULL DEFAULT 'design' CHECK (state IN ('design','assembled'))
);
