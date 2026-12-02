from math import sqrt

from core.errors import DomainError

from domain import plan_store, scenes

PASS_RMSE = 6
WINDOW_FLOOR = 0.92


def _lock_ready_plan(conn, arrangement_id, actor):
    plan = plan_store.get(conn, arrangement_id)
    scene = scenes.get(conn, plan["scene_id"], lock=True)
    plan = plan_store.get(conn, arrangement_id, lock=True)
    if plan["state"] != "ready" or actor == plan["operator_id"]:
        raise DomainError(409, "Only a separate reader may verify a ready arrangement")
    return scene, plan


def _drift_correct(base_window, body):
    span = (body.window_end_at - body.window_start_at).total_seconds()
    corrected = []
    for stamp, raw in zip(body.measured_at, body.observed, strict=True):
        ratio = (stamp - body.window_start_at).total_seconds() / span
        lamp = body.window_start + (body.window_end - body.window_start) * ratio
        corrected.append(raw * base_window / lamp)
    return corrected


def _same_reading(conn, row, body):
    if row["supersedes"] is None:
        same_target = body.supersedes is None
    else:
        target = conn.execute(
            "SELECT id FROM readback_segments WHERE arrangement_id=%s AND client_key=%s",
            (row["arrangement_id"], body.supersedes or ""),
        ).fetchone()
        same_target = target is not None and target["id"] == row["supersedes"]
    return (
        same_target
        and row["monitor_window"] == body.monitor_window
        and list(row["cells"]) == list(body.cells)
        and list(row["observed"]) == list(body.observed)
        and list(row["measured_at"]) == list(body.measured_at)
        and row["window_start"] == body.window_start
        and row["window_start_at"] == body.window_start_at
        and row["window_end"] == body.window_end
        and row["window_end_at"] == body.window_end_at
    )


def record_segment(conn, arrangement_id, body, actor):
    first = plan_store.get(conn, arrangement_id)
    scene = scenes.get(conn, first["scene_id"], lock=True)
    plan = plan_store.get(conn, arrangement_id, lock=True)
    if plan["state"] == "installed":
        raise DomainError(409, "Sign-off already sealed the readback segments")
    if plan["state"] != "ready" or actor == plan["operator_id"]:
        raise DomainError(409, "Only a separate reader may verify a ready arrangement")
    if body.monitor_window not in scene["bright_windows"]:
        raise DomainError(422, "The drift monitor must be one of the protected bright windows")

    session = conn.execute(
        "SELECT reader_id, monitor_window FROM readback_segments WHERE arrangement_id=%s LIMIT 1",
        (arrangement_id,),
    ).fetchone()
    if session is not None:
        if session["reader_id"] != actor:
            raise DomainError(409, "One independent reader owns this readback session")
        if session["monitor_window"] != body.monitor_window:
            raise DomainError(409, "One bright window monitors lamp drift for the whole readback")

    replay = conn.execute(
        "SELECT * FROM readback_segments WHERE arrangement_id=%s AND client_key=%s",
        (arrangement_id, body.client_key),
    ).fetchone()
    if replay is not None:
        if not _same_reading(conn, replay, body):
            raise DomainError(409, "Segment key was already recorded with different readings")
        return replay

    replaced = None
    if body.supersedes is not None:
        replaced = conn.execute(
            "SELECT * FROM readback_segments WHERE arrangement_id=%s AND client_key=%s",
            (arrangement_id, body.supersedes),
        ).fetchone()
        if replaced is None:
            raise DomainError(404, "The segment to re-measure was not found")
        if replaced["superseded_by"] is not None:
            raise DomainError(409, "That segment was already re-measured; replace the newer segment")
        if sorted(replaced["cells"]) != sorted(body.cells):
            raise DomainError(422, "A re-measurement must cover the same cells as the segment it replaces")

    overlap = conn.execute(
        "SELECT client_key FROM readback_segments WHERE arrangement_id=%s AND superseded_by IS NULL "
        "AND id <> %s AND cells && %s::integer[]",
        (arrangement_id, replaced["id"] if replaced else 0, body.cells),
    ).fetchone()
    if overlap is not None:
        raise DomainError(409, f"Cells are already measured by segment {overlap['client_key']}")

    corrected = _drift_correct(scene["base_light"][body.monitor_window], body)
    row = conn.execute(
        "INSERT INTO readback_segments(arrangement_id,reader_id,client_key,monitor_window,cells,observed,"
        "measured_at,window_start,window_start_at,window_end,window_end_at,corrected,supersedes) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (
            arrangement_id, actor, body.client_key, body.monitor_window, body.cells, body.observed,
            body.measured_at, body.window_start, body.window_start_at, body.window_end,
            body.window_end_at, corrected, replaced["id"] if replaced else None,
        ),
    ).fetchone()
    if replaced is not None:
        conn.execute("UPDATE readback_segments SET superseded_by=%s WHERE id=%s", (row["id"], replaced["id"]))
    return row


def sign(conn, arrangement_id, client_keys, actor):
    scene, plan = _lock_ready_plan(conn, arrangement_id, actor)
    segments = conn.execute(
        "SELECT * FROM readback_segments WHERE arrangement_id=%s AND superseded_by IS NULL ORDER BY id",
        (arrangement_id,),
    ).fetchall()
    if not segments:
        raise DomainError(409, "No readback segments recorded for this arrangement")
    if any(row["reader_id"] != actor for row in segments):
        raise DomainError(409, "Only the reader who measured the segments may sign them off")
    if {row["client_key"] for row in segments} != set(client_keys):
        raise DomainError(409, "Readback segments changed since this sign-off was prepared")
    covered = [cell for row in segments for cell in row["cells"]]
    if sorted(covered) != list(range(12)):
        raise DomainError(422, "Segments must measure each of the twelve cells exactly once")

    raw, corrected = [0.0] * 12, [0.0] * 12
    for row in segments:
        for cell, observed, fixed in zip(row["cells"], row["observed"], row["corrected"], strict=True):
            raw[cell], corrected[cell] = observed, fixed
    dark_windows = [i for i in scene["bright_windows"] if raw[i] < WINDOW_FLOOR * scene["base_light"][i]]
    error = sqrt(sum((a - b) ** 2 for a, b in zip(plan["projected_light"], corrected, strict=True)) / 12)
    passed = not dark_windows and error <= PASS_RMSE
    record = conn.execute(
        "INSERT INTO window_readbacks(arrangement_id,reader_id,observed,corrected,discrepancy,"
        "failed_windows,state,segments) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (
            arrangement_id, actor, raw, corrected, error, dark_windows,
            "accepted" if passed else "reposition", [row["id"] for row in segments],
        ),
    ).fetchone()
    if passed:
        conn.execute("UPDATE shadow_paper SET state='installed' WHERE id IN "
                     "(SELECT paper_id FROM shade_placements WHERE arrangement_id=%s)", (arrangement_id,))
        conn.execute("UPDATE shade_arrangements SET state='installed' WHERE id=%s", (arrangement_id,))
        conn.execute("UPDATE paper_scenes SET state='assembled' WHERE id=%s", (scene["id"],))
    return record
