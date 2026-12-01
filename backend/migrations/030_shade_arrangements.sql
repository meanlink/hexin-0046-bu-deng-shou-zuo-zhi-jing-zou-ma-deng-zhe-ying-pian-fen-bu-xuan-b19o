CREATE TABLE shade_arrangements (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scene_id bigint NOT NULL REFERENCES paper_scenes(id),
    operator_id bigint NOT NULL REFERENCES users(id),
    job_id bigint NOT NULL UNIQUE REFERENCES jobs(id),
    state text NOT NULL DEFAULT 'estimating' CHECK (state IN ('estimating','ready','poor_fit','installed','returned')),
    fit_rmse double precision CHECK (fit_rmse >= 0),
    projected_light double precision[] CHECK (cardinality(projected_light)=12)
);
CREATE UNIQUE INDEX active_shade_design ON shade_arrangements(scene_id) WHERE state NOT IN ('installed','returned');

CREATE TABLE shade_placements (
    arrangement_id bigint NOT NULL REFERENCES shade_arrangements(id),
    paper_id bigint NOT NULL REFERENCES shadow_paper(id),
    anchor integer NOT NULL CHECK (anchor BETWEEN 0 AND 11),
    gain double precision CHECK (gain >= 0),
    PRIMARY KEY (arrangement_id, paper_id)
);
