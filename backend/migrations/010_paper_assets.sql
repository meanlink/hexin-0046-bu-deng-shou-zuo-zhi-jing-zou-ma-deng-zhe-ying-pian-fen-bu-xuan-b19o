CREATE TABLE lantern_rotors (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code text NOT NULL UNIQUE,
    cells integer NOT NULL CHECK (cells=12)
);
CREATE TABLE shadow_paper (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    serial text NOT NULL UNIQUE,
    rotor_id bigint NOT NULL REFERENCES lantern_rotors(id),
    attenuation double precision[] NOT NULL CHECK (cardinality(attenuation) BETWEEN 1 AND 5),
    state text NOT NULL DEFAULT 'stock' CHECK (state IN ('stock','held','installed'))
);
