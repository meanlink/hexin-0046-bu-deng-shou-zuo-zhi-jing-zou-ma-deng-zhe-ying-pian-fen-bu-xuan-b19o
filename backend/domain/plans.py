from core.errors import DomainError
from core.jobs import enqueue

from domain import arc_fit, library, plan_store, scenes

TASK = "solve_rotor_shades"


def open_plan(conn, scene_id, placements, actor):
    scene = scenes.get(conn, scene_id, lock=True)
    if scene["state"] != "design":
        raise DomainError(409, "This scene already has an assembled rotor")
    ids = [row.paper_id for row in placements]
    if len(set(ids)) != len(ids):
        raise DomainError(422, "Each physical paper strip can be used only once")
    stock = library.lock_paper(conn, ids)
    arc_fit.check_layout(scene, placements, stock)
    job = enqueue(conn, TASK, {"scene_id": scene_id})
    plan = conn.execute(
        "INSERT INTO shade_arrangements(scene_id,operator_id,job_id) VALUES (%s,%s,%s) RETURNING *",
        (scene_id, actor, job["id"]),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO shade_placements(arrangement_id,paper_id,anchor) VALUES (%s,%s,%s)",
                           [(plan["id"], row.paper_id, row.anchor) for row in placements])
    conn.execute("UPDATE shadow_paper SET state='held' WHERE id=ANY(%s)", (ids,))
    return plan


def execute(conn, scene_id):
    scene = scenes.get(conn, scene_id, lock=True)
    plan = conn.execute("SELECT * FROM shade_arrangements WHERE scene_id=%s AND state='estimating'",
                        (scene_id,)).fetchone()
    options = plan_store.placements(conn, plan["id"])
    weights, result, rmse, feasible = arc_fit.fit(scene["base_light"], scene["target_light"], options)
    for paper, gain in zip(options, weights, strict=True):
        conn.execute("UPDATE shade_placements SET gain=%s WHERE arrangement_id=%s AND paper_id=%s",
                     (gain, plan["id"], paper["paper_id"]))
    conn.execute(
        "UPDATE shade_arrangements SET state=%s,fit_rmse=%s,projected_light=%s WHERE id=%s",
        ("ready" if feasible else "poor_fit", rmse, result, plan["id"]),
    )
    return plan_store.detail(conn, plan["id"])


def release(conn, arrangement_id):
    plan = plan_store.get(conn, arrangement_id)
    scenes.get(conn, plan["scene_id"], lock=True)
    current = plan_store.get(conn, arrangement_id, lock=True)
    if current["state"] == "returned":
        return current
    if current["state"] == "estimating":
        job = conn.execute("SELECT status FROM jobs WHERE id=%s", (current["job_id"],)).fetchone()
        if job["status"] != "failed":
            raise DomainError(409, "Wait for the reserve's current estimate")
    elif current["state"] == "installed":
        raise DomainError(409, "Installed pieces cannot be returned by this arrangement")
    conn.execute("UPDATE shadow_paper SET state='stock' WHERE id IN "
                 "(SELECT paper_id FROM shade_placements WHERE arrangement_id=%s)", (arrangement_id,))
    return conn.execute("UPDATE shade_arrangements SET state='returned' WHERE id=%s RETURNING *",
                        (arrangement_id,)).fetchone()
