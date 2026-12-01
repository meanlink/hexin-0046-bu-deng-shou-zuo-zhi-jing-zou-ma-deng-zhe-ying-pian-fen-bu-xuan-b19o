def seed(conn):
    rotor = conn.execute("INSERT INTO lantern_rotors(code,cells) VALUES ('LANTERN-12',12) "
                         "ON CONFLICT (code) DO NOTHING RETURNING id").fetchone()
    if not rotor:
        return
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO shadow_paper(rotor_id,serial,attenuation) VALUES (%s,%s,%s)",
                           [(rotor["id"], tag, values) for tag, values in [
                               ("STRIP-A", [8, 40, 30]), ("STRIP-B", [25, 45]), ("STRIP-C", [10, 16]),
                           ]])
