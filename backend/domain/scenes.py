from core.errors import DomainError

from domain import library


def get(conn, key, *, lock=False):
    sql = "SELECT * FROM paper_scenes WHERE id=%s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(sql, (key,)).fetchone()
    if not row:
        raise DomainError(404, "Paper scene not found")
    return row


def open_scene(conn, rotor_id, body):
    if library.rotor(conn, rotor_id)["cells"] != len(body.baseline):
        raise DomainError(422, "Baseline must have one read for every rotor cell")
    return conn.execute(
        "INSERT INTO paper_scenes(rotor_id,code,base_light,target_light,bright_windows) "
        "VALUES (%s,%s,%s,%s,%s) RETURNING *",
        (rotor_id, body.code, body.baseline, body.target, body.bright_windows),
    ).fetchone()
