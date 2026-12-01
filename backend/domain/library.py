from core.errors import DomainError


def rotor(conn, key):
    found = conn.execute("SELECT * FROM lantern_rotors WHERE id=%s", (key,)).fetchone()
    if not found:
        raise DomainError(404, "Lantern rotor not found")
    return found


def list_stock(conn, key):
    rotor(conn, key)
    return conn.execute("SELECT * FROM shadow_paper WHERE rotor_id=%s ORDER BY serial", (key,)).fetchall()


def lock_paper(conn, ids):
    data = conn.execute("SELECT * FROM shadow_paper WHERE id=ANY(%s) ORDER BY id FOR UPDATE", (ids,)).fetchall()
    if len(data) != len(ids):
        raise DomainError(404, "Shade strip not found")
    if any(row["state"] != "stock" for row in data):
        raise DomainError(409, "A paper strip is held or already installed")
    return {row["id"]: row for row in data}
