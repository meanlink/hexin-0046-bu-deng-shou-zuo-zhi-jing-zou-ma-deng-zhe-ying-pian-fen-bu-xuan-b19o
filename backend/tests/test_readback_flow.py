"""End-to-end tests of the segmented readback protocol.

A real uvicorn server runs the assembled FastAPI app; only the psycopg
connection is faked in memory, so routing, JWT auth, validation, domain
rules and JSON serialization all execute for real.
"""

import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest
import uvicorn

from core.passwords import encode_password

T0 = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
PASSWORD_HASHES = {
    "admin": encode_password("admin-pass"),
    "operator": encode_password("operator-pass"),
    "viewer": encode_password("viewer-pass"),
}
TARGET = [80, 85, 100, 100, 100, 80, 64, 100, 100, 100, 100, 96]


def norm(sql):
    return " ".join(sql.split())


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class FakeConn:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, params=()):
        return FakeCursor(self.db.dispatch(norm(sql), list(params)))

    def cursor(self):
        return self

    def executemany(self, sql, rows):
        for params in rows:
            self.db.dispatch(norm(sql), list(params))


class FakeDB:
    def __init__(self):
        self.users = [
            {"id": i + 1, "username": name, "password": PASSWORD_HASHES[name], "role": name, "active": True}
            for i, name in enumerate(("admin", "operator", "viewer"))
        ]
        self.rotors = [{"id": 1, "code": "LANTERN-12", "cells": 12}]
        self.papers = [
            {"id": 1, "serial": "STRIP-A", "rotor_id": 1, "attenuation": [8, 40, 30], "state": "stock"},
            {"id": 2, "serial": "STRIP-B", "rotor_id": 1, "attenuation": [25, 45], "state": "stock"},
            {"id": 3, "serial": "STRIP-C", "rotor_id": 1, "attenuation": [10, 16], "state": "stock"},
        ]
        self.scenes, self.jobs, self.arrangements, self.placements = [], [], [], []
        self.segments, self.readbacks, self.audit = [], [], []
        self.seq = {}

    def next_id(self, table):
        self.seq[table] = self.seq.get(table, 0) + 1
        return self.seq[table]

    @staticmethod
    def copies(rows):
        return [dict(row) for row in rows]

    def dispatch(self, sql, p):
        now = datetime.now(timezone.utc)
        # --- auth / audit -------------------------------------------------
        if sql == "SELECT id, username, role FROM users WHERE id = %s AND active":
            return self.copies([u for u in self.users if u["id"] == p[0] and u["active"]])
        if sql == "SELECT id, username, role, password FROM users WHERE username = %s AND active":
            return self.copies([u for u in self.users if u["username"] == p[0] and u["active"]])
        if sql.startswith("INSERT INTO audit_events"):
            self.audit.append({"id": self.next_id("audit"), "request_id": p[0], "actor": p[1],
                               "method": p[2], "path": p[3], "status": p[4], "happened_at": now})
            return []
        # --- catalog ------------------------------------------------------
        if sql == "SELECT * FROM lantern_rotors WHERE id=%s":
            return self.copies([r for r in self.rotors if r["id"] == p[0]])
        if sql == "SELECT * FROM shadow_paper WHERE rotor_id=%s ORDER BY serial":
            return self.copies(sorted((s for s in self.papers if s["rotor_id"] == p[0]),
                                      key=lambda s: s["serial"]))
        if sql == "SELECT * FROM shadow_paper WHERE id=ANY(%s) ORDER BY id FOR UPDATE":
            return self.copies(sorted((s for s in self.papers if s["id"] in p[0]),
                                      key=lambda s: s["id"]))
        if sql.startswith("INSERT INTO paper_scenes"):
            row = {"id": self.next_id("scenes"), "rotor_id": p[0], "code": p[1], "base_light": p[2],
                   "target_light": p[3], "bright_windows": p[4], "state": "design"}
            self.scenes.append(row)
            return [dict(row)]
        if sql in ("SELECT * FROM paper_scenes WHERE id=%s",
                   "SELECT * FROM paper_scenes WHERE id=%s FOR UPDATE"):
            return self.copies([s for s in self.scenes if s["id"] == p[0]])
        # --- arrangements -------------------------------------------------
        if sql.startswith("INSERT INTO jobs"):
            payload = p[1].obj if hasattr(p[1], "obj") else p[1]
            row = {"id": self.next_id("jobs"), "kind": p[0], "payload": payload, "status": "queued",
                   "result": None, "error": None, "created_at": now, "completed_at": None}
            self.jobs.append(row)
            return [{"id": row["id"], "kind": row["kind"], "status": row["status"]}]
        if sql.startswith("INSERT INTO shade_arrangements"):
            row = {"id": self.next_id("arrangements"), "scene_id": p[0], "operator_id": p[1],
                   "job_id": p[2], "state": "estimating", "fit_rmse": None, "projected_light": None}
            self.arrangements.append(row)
            return [dict(row)]
        if sql.startswith("INSERT INTO shade_placements"):
            self.placements.append({"arrangement_id": p[0], "paper_id": p[1], "anchor": p[2], "gain": None})
            return []
        if sql == "UPDATE shadow_paper SET state='held' WHERE id=ANY(%s)":
            for paper in self.papers:
                if paper["id"] in p[0]:
                    paper["state"] = "held"
            return []
        if sql in ("SELECT * FROM shade_arrangements WHERE id=%s",
                   "SELECT * FROM shade_arrangements WHERE id=%s FOR UPDATE"):
            return self.copies([a for a in self.arrangements if a["id"] == p[0]])
        if sql == "SELECT * FROM shade_arrangements WHERE scene_id=%s AND state='estimating'":
            return self.copies([a for a in self.arrangements
                                if a["scene_id"] == p[0] and a["state"] == "estimating"])
        if sql.startswith("SELECT p.paper_id,p.anchor,p.gain,s.serial,s.attenuation,s.state AS paper_state"):
            rows = []
            for pl in self.placements:
                if pl["arrangement_id"] != p[0]:
                    continue
                paper = next(s for s in self.papers if s["id"] == pl["paper_id"])
                rows.append({"paper_id": pl["paper_id"], "anchor": pl["anchor"], "gain": pl["gain"],
                             "serial": paper["serial"], "attenuation": paper["attenuation"],
                             "paper_state": paper["state"]})
            return sorted(rows, key=lambda r: r["paper_id"])
        if sql == "UPDATE shade_placements SET gain=%s WHERE arrangement_id=%s AND paper_id=%s":
            for pl in self.placements:
                if pl["arrangement_id"] == p[1] and pl["paper_id"] == p[2]:
                    pl["gain"] = p[0]
            return []
        if sql == "UPDATE shade_arrangements SET state=%s,fit_rmse=%s,projected_light=%s WHERE id=%s":
            for a in self.arrangements:
                if a["id"] == p[3]:
                    a.update(state=p[0], fit_rmse=p[1], projected_light=p[2])
            return []
        # --- readback segments --------------------------------------------
        if sql == "SELECT reader_id, monitor_window FROM readback_segments WHERE arrangement_id=%s LIMIT 1":
            return self.copies([s for s in self.segments if s["arrangement_id"] == p[0]][:1])
        if sql.endswith("FROM readback_segments WHERE arrangement_id=%s AND client_key=%s"):
            return self.copies([s for s in self.segments
                                if s["arrangement_id"] == p[0] and s["client_key"] == p[1]])
        if sql.startswith("SELECT client_key FROM readback_segments"):
            return self.copies([s for s in self.segments
                                if s["arrangement_id"] == p[0] and s["superseded_by"] is None
                                and s["id"] != p[1] and set(s["cells"]) & set(p[2])][:1])
        if sql.startswith("INSERT INTO readback_segments"):
            row = {"id": self.next_id("segments"), "arrangement_id": p[0], "reader_id": p[1],
                   "client_key": p[2], "monitor_window": p[3], "cells": p[4], "observed": p[5],
                   "measured_at": p[6], "window_start": p[7], "window_start_at": p[8],
                   "window_end": p[9], "window_end_at": p[10], "corrected": p[11],
                   "supersedes": p[12], "superseded_by": None, "recorded_at": now}
            self.segments.append(row)
            return [dict(row)]
        if sql == "UPDATE readback_segments SET superseded_by=%s WHERE id=%s":
            for s in self.segments:
                if s["id"] == p[1]:
                    s["superseded_by"] = p[0]
            return []
        if sql == "SELECT * FROM readback_segments WHERE arrangement_id=%s AND superseded_by IS NULL ORDER BY id":
            return self.copies([s for s in self.segments
                                if s["arrangement_id"] == p[0] and s["superseded_by"] is None])
        if sql == "SELECT * FROM readback_segments WHERE arrangement_id=%s ORDER BY id":
            return self.copies([s for s in self.segments if s["arrangement_id"] == p[0]])
        # --- sign-off -------------------------------------------------------
        if sql.startswith("INSERT INTO window_readbacks"):
            row = {"id": self.next_id("readbacks"), "arrangement_id": p[0], "reader_id": p[1],
                   "observed": p[2], "corrected": p[3], "discrepancy": p[4], "failed_windows": p[5],
                   "state": p[6], "segments": p[7], "checked_at": now}
            self.readbacks.append(row)
            return [dict(row)]
        if sql.startswith("SELECT id,discrepancy,failed_windows,state,observed,corrected,segments "
                          "FROM window_readbacks"):
            return self.copies([r for r in self.readbacks if r["arrangement_id"] == p[0]])
        if sql == "UPDATE shadow_paper SET state='installed' WHERE id IN " \
                  "(SELECT paper_id FROM shade_placements WHERE arrangement_id=%s)":
            used = {pl["paper_id"] for pl in self.placements if pl["arrangement_id"] == p[0]}
            for paper in self.papers:
                if paper["id"] in used:
                    paper["state"] = "installed"
            return []
        if sql == "UPDATE shade_arrangements SET state='installed' WHERE id=%s":
            for a in self.arrangements:
                if a["id"] == p[0]:
                    a["state"] = "installed"
            return []
        if sql == "UPDATE paper_scenes SET state='assembled' WHERE id=%s":
            for s in self.scenes:
                if s["id"] == p[0]:
                    s["state"] = "assembled"
            return []
        raise AssertionError(f"Unhandled SQL: {sql} {p}")


HOLDER = {"db": None}


def fake_connect(*_args, **_kwargs):
    return FakeConn(HOLDER["db"])


def build_app():
    from fastapi import FastAPI

    from core import audit, auth_routes, errors, jobs, runtime_routes
    from core.request_context import RequestContextMiddleware
    from domain.routes import router

    app = FastAPI()
    app.add_middleware(audit.AuditMiddleware)
    app.add_middleware(RequestContextMiddleware)
    errors.install(app)
    for api in (runtime_routes.router, auth_routes.router, jobs.router, router):
        app.include_router(api)
    return app


@pytest.fixture(scope="module")
def server():
    import core.db

    original = core.db.psycopg.connect
    core.db.psycopg.connect = fake_connect
    config = uvicorn.Config(build_app(), host="127.0.0.1", port=18231, log_level="error")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(200):
        if srv.started:
            break
        time.sleep(0.05)
    yield "http://127.0.0.1:18231"
    srv.should_exit = True
    thread.join(timeout=5)
    core.db.psycopg.connect = original


@pytest.fixture()
def db(server):
    HOLDER["db"] = FakeDB()
    return HOLDER["db"]


def call(method, url, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def login(base, name):
    status, body = call("POST", f"{base}/auth/login", body={"username": name, "password": f"{name}-pass"})
    assert status == 200, body
    return body["access_token"]


def ready_arrangement(base, code="SCENE-1"):
    operator = login(base, "operator")
    status, scene = call("POST", f"{base}/rotors/1/scenes", operator, {
        "code": code, "baseline": [100.0] * 12, "target": TARGET, "bright_windows": [3, 8]})
    assert status == 201, scene
    status, plan = call("POST", f"{base}/scenes/{scene['id']}/arrangements", operator, {
        "placements": [{"paper_id": 1, "anchor": 11}, {"paper_id": 2, "anchor": 5}]})
    assert status == 202, plan
    from domain import plans

    result = plans.execute(FakeConn(HOLDER["db"]), scene["id"])
    assert result["state"] == "ready", result
    return scene, plan


def segment_body(key, cells, lamp_start=100.0, lamp_end=90.0, window=3, supersedes=None, raw=None):
    body = {
        "client_key": key,
        "monitor_window": window,
        "cells": cells,
        "observed": [raw(c) if raw else TARGET[c] * (lamp_start + lamp_end) / 200 for c in cells],
        "measured_at": [(T0 + timedelta(minutes=5)).isoformat()] * len(cells),
        "window_start": lamp_start,
        "window_start_at": T0.isoformat(),
        "window_end": lamp_end,
        "window_end_at": (T0 + timedelta(minutes=10)).isoformat(),
    }
    if supersedes:
        body["supersedes"] = supersedes
    return body


def post_segment(base, plan_id, body, token=None):
    return call("POST", f"{base}/arrangements/{plan_id}/readback/segments",
                token or login(base, "admin"), body)


def sign(base, plan_id, keys, token=None):
    return call("POST", f"{base}/arrangements/{plan_id}/readback/sign",
                token or login(base, "admin"), {"segments": keys})


def test_happy_path_with_remeasure_retry_and_signoff(server, db):
    scene, plan = ready_arrangement(server)
    plan_id = plan["id"]
    admin = login(server, "admin")

    status, seg1 = post_segment(server, plan_id, segment_body("seg-1", [0, 1, 2, 3]), admin)
    assert status == 201, seg1
    # lamp drifts 100 -> 90, cells read at the midpoint: lamp 95, corrected back to baseline share
    assert seg1["corrected"][0] == pytest.approx(TARGET[0])
    assert seg1["reader_id"] == 1

    # disconnect retry: identical payload is idempotent, no duplicate segment
    status, replay = post_segment(server, plan_id, segment_body("seg-1", [0, 1, 2, 3]), admin)
    assert status == 201 and replay["id"] == seg1["id"]
    assert len(db.segments) == 1

    # same key with different readings is a conflict, not an overwrite
    changed = segment_body("seg-1", [0, 1, 2, 3])
    changed["observed"][0] += 1
    status, body = post_segment(server, plan_id, changed, admin)
    assert status == 409

    status, seg2 = post_segment(server, plan_id, segment_body("seg-2", [4, 5, 6, 7]), admin)
    assert status == 201
    status, seg3 = post_segment(server, plan_id, segment_body("seg-3", [8, 9, 10, 11]), admin)
    assert status == 201

    # cells already covered by an effective segment are rejected
    status, body = post_segment(server, plan_id, segment_body("seg-x", [7]), admin)
    assert status == 409

    # sign-off over a stale set fails once a re-measurement landed first
    status, seg2b = post_segment(server, plan_id, segment_body("seg-2b", [4, 5, 6, 7],
                                                               supersedes="seg-2"), admin)
    assert status == 201 and seg2b["supersedes"] == seg2["id"]
    status, body = sign(server, plan_id, ["seg-1", "seg-2", "seg-3"], admin)
    assert status == 409

    # a late retry of the replaced segment must not resurrect it over the re-measurement
    status, replay = post_segment(server, plan_id, segment_body("seg-2", [4, 5, 6, 7]), admin)
    assert status == 201 and replay["id"] == seg2["id"] and replay["superseded_by"] == seg2b["id"]
    effective = [s for s in db.segments if s["superseded_by"] is None]
    assert {s["client_key"] for s in effective} == {"seg-1", "seg-2b", "seg-3"}

    # re-measuring an already replaced segment is refused
    status, body = post_segment(server, plan_id, segment_body("seg-2c", [4, 5, 6, 7],
                                                              supersedes="seg-2"), admin)
    assert status == 409

    # retrying the re-measurement itself is idempotent; retargeting its key is not
    status, replay = post_segment(server, plan_id, segment_body("seg-2b", [4, 5, 6, 7],
                                                                supersedes="seg-2"), admin)
    assert status == 201 and replay["id"] == seg2b["id"]
    assert len(db.segments) == 4
    status, body = post_segment(server, plan_id, segment_body("seg-2b", [4, 5, 6, 7],
                                                              supersedes="seg-1"), admin)
    assert status == 409

    status, record = sign(server, plan_id, ["seg-1", "seg-2b", "seg-3"], admin)
    assert status == 201, record
    assert record["state"] == "accepted"
    assert record["discrepancy"] == pytest.approx(0, abs=1e-9)
    assert record["failed_windows"] == []

    # sign-off sealed the segments: neither new segments nor re-measurements get in
    status, body = post_segment(server, plan_id, segment_body("seg-4", [0]), admin)
    assert status == 409
    status, body = post_segment(server, plan_id, segment_body("seg-1b", [0, 1, 2, 3],
                                                              supersedes="seg-1"), admin)
    assert status == 409

    # papers installed, scene assembled
    status, stock = call("GET", f"{server}/rotors/1/shade-stock", login(server, "viewer"))
    assert {p["serial"]: p["state"] for p in stock} == {
        "STRIP-A": "installed", "STRIP-B": "installed", "STRIP-C": "stock"}

    # the arrangement endpoint exposes the adopted segments and their raw readings
    status, detail = call("GET", f"{server}/arrangements/{plan_id}", login(server, "viewer"))
    assert status == 200
    assert len(detail["segments"]) == 4  # includes the superseded seg-2
    adopted = detail["readbacks"][0]["segments"]
    assert {s["client_key"] for s in adopted} == {"seg-1", "seg-2b", "seg-3"}
    raw = [0.0] * 12
    for seg in adopted:
        for cell, observed in zip(seg["cells"], seg["observed"]):
            raw[cell] = observed
    assert raw == pytest.approx([t * 0.95 for t in TARGET])
    assert detail["readbacks"][0]["observed"] == pytest.approx([t * 0.95 for t in TARGET])
    assert detail["readbacks"][0]["corrected"] == pytest.approx(TARGET)


def test_bright_windows_are_checked_on_raw_readings(server, db):
    scene, plan = ready_arrangement(server, "SCENE-RAW")
    plan_id = plan["id"]
    admin = login(server, "admin")

    # window cell 3 reads 91 raw (< 92% of baseline) although drift correction repairs it
    def raw(cell):
        return 91.0 if cell == 3 else TARGET[cell] * 0.95

    for key, cells in (("s1", [0, 1, 2, 3]), ("s2", [4, 5, 6, 7]), ("s3", [8, 9, 10, 11])):
        status, _ = post_segment(server, plan_id, segment_body(key, cells, raw=raw), admin)
        assert status == 201
    status, record = sign(server, plan_id, ["s1", "s2", "s3"], admin)
    assert status == 201
    assert record["state"] == "reposition"
    assert record["failed_windows"] == [3]
    # arrangement stays ready: re-measure the dark segment and sign again
    def bright(cell):
        return TARGET[cell] * 0.95

    status, _ = post_segment(server, plan_id, segment_body("s1b", [0, 1, 2, 3],
                                                           supersedes="s1", raw=bright), admin)
    assert status == 201
    status, record = sign(server, plan_id, ["s1b", "s2", "s3"], admin)
    assert status == 201 and record["state"] == "accepted"


def test_signoff_requires_full_twelve_cell_coverage(server, db):
    scene, plan = ready_arrangement(server, "SCENE-GAP")
    plan_id = plan["id"]
    admin = login(server, "admin")
    post_segment(server, plan_id, segment_body("s1", [0, 1, 2, 3]), admin)
    post_segment(server, plan_id, segment_body("s2", [4, 5, 6, 7]), admin)
    status, body = sign(server, plan_id, ["s1", "s2"], admin)
    assert status == 422
    status, body = sign(server, plan_id, [], admin)
    assert status == 422  # empty list rejected by the contract


def test_signoff_before_any_segment_fails(server, db):
    scene, plan = ready_arrangement(server, "SCENE-EMPTY")
    status, body = sign(server, plan["id"], ["s1"])
    assert status == 409


def test_segment_rules(server, db):
    scene, plan = ready_arrangement(server, "SCENE-RULES")
    plan_id = plan["id"]
    admin, operator, viewer = (login(server, n) for n in ("admin", "operator", "viewer"))

    # only the independent reader (admin) may submit; operator and viewer are refused
    assert post_segment(server, plan_id, segment_body("s1", [0]), operator)[0] == 403
    assert post_segment(server, plan_id, segment_body("s1", [0]), viewer)[0] == 403

    # the drift monitor must be a protected bright window
    assert post_segment(server, plan_id, segment_body("s1", [0], window=4), admin)[0] == 422

    assert post_segment(server, plan_id, segment_body("s1", [0, 1, 2, 3]), admin)[0] == 201
    # one reader, one monitor window per readback session
    assert post_segment(server, plan_id, segment_body("s2", [4], window=8), admin)[0] == 409

    # a re-measurement must cover exactly the cells of the segment it replaces
    assert post_segment(server, plan_id, segment_body("s1b", [0, 1], supersedes="s1"), admin)[0] == 422
    # and the replaced segment must exist
    assert post_segment(server, plan_id, segment_body("s9", [9], supersedes="nope"), admin)[0] == 404


def test_segments_wait_for_a_ready_arrangement(server, db):
    operator = login(server, "operator")
    status, scene = call("POST", f"{server}/rotors/1/scenes", operator, {
        "code": "SCENE-WAIT", "baseline": [100.0] * 12, "target": TARGET, "bright_windows": [3, 8]})
    status, plan = call("POST", f"{server}/scenes/{scene['id']}/arrangements", operator, {
        "placements": [{"paper_id": 1, "anchor": 11}, {"paper_id": 2, "anchor": 5}]})
    status, body = post_segment(server, plan["id"], segment_body("s1", [0, 1, 2, 3]))
    assert status == 409
