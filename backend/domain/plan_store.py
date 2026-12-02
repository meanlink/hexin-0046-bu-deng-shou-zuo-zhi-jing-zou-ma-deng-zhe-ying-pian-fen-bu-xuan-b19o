from core.errors import DomainError


def get(conn, key, *, lock=False):
    row = conn.execute("SELECT * FROM shade_arrangements WHERE id=%s" + (" FOR UPDATE" if lock else ""), (key,)).fetchone()
    if not row:
        raise DomainError(404, "Shade arrangement not found")
    return row


def placements(conn, key):
    return conn.execute(
        "SELECT p.paper_id,p.anchor,p.gain,s.serial,s.attenuation,s.state AS paper_state FROM shade_placements p "
        "JOIN shadow_paper s ON s.id=p.paper_id WHERE p.arrangement_id=%s ORDER BY p.paper_id",
        (key,),
    ).fetchall()


def detail(conn, key):
    row = get(conn, key)
    checks = conn.execute(
        "SELECT id,discrepancy,failed_windows,state,observed,corrected,segments FROM window_readbacks "
        "WHERE arrangement_id=%s ORDER BY id",
        (key,),
    ).fetchall()
    segments = conn.execute(
        "SELECT * FROM readback_segments WHERE arrangement_id=%s ORDER BY id", (key,),
    ).fetchall()
    by_id = {segment["id"]: segment for segment in segments}
    for check in checks:
        check["segments"] = [by_id[segment_id] for segment_id in check["segments"] if segment_id in by_id]
    return {**row, "placements": placements(conn, key), "readbacks": checks, "segments": segments}
