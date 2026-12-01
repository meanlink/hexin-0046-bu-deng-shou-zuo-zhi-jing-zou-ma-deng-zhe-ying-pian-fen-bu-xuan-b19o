from math import sqrt

from core.errors import DomainError

from domain import plan_store, scenes


def check(conn, arrangement_id, readings, actor):
    first = plan_store.get(conn, arrangement_id)
    scene = scenes.get(conn, first["scene_id"], lock=True)
    plan = plan_store.get(conn, arrangement_id, lock=True)
    if plan["state"] != "ready" or actor == plan["operator_id"]:
        raise DomainError(409, "Only a separate reader may verify a ready arrangement")
    dark_windows = [i for i in scene["bright_windows"] if readings[i] < 0.92 * scene["base_light"][i]]
    error = sqrt(sum((a - b)**2 for a, b in zip(plan["projected_light"], readings, strict=True)) / 12)
    passed = not dark_windows and error <= 6
    record = conn.execute(
        "INSERT INTO window_readbacks(arrangement_id,reader_id,observed,discrepancy,failed_windows,state) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (arrangement_id, actor, readings, error, dark_windows, "accepted" if passed else "reposition"),
    ).fetchone()
    if passed:
        conn.execute("UPDATE shadow_paper SET state='installed' WHERE id IN "
                     "(SELECT paper_id FROM shade_placements WHERE arrangement_id=%s)", (arrangement_id,))
        conn.execute("UPDATE shade_arrangements SET state='installed' WHERE id=%s", (arrangement_id,))
        conn.execute("UPDATE paper_scenes SET state='assembled' WHERE id=%s", (scene["id"],))
    return record
