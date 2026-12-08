"""Hosted public-demo mode (Vercel Services) and the vercel.json configuration."""
import json
import os
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pdf_util import NOTE_PDF

import hosting
import main
from main import app

ROOT = Path(__file__).resolve().parents[2]
PDF = NOTE_PDF
COOKIE = hosting.SESSION_COOKIE


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("AARA_HOSTED_DEMO", "1")
    monkeypatch.setenv("AARA_DEMO_SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "shared.db"))
    return tmp_path / "sessions"


def visitor():
    # Secure cookies are only sent over HTTPS, as on Vercel.
    return TestClient(app, base_url="https://testserver")


# --------------------------------------------------------------------------
# Mode selection
# --------------------------------------------------------------------------

@pytest.mark.parametrize("env,expected", [
    ({}, False), ({"VERCEL": "1"}, True), ({"AARA_HOSTED_DEMO": "1"}, True),
    ({"VERCEL": "1", "AARA_HOSTED_DEMO": "0"}, False), ({"AARA_HOSTED_DEMO": "yes"}, False),
])
def test_hosted_mode_switch(monkeypatch, env, expected):
    for k in ("VERCEL", "AARA_HOSTED_DEMO"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert hosting.is_hosted_demo() is expected


def test_docker_compose_mode_unchanged(tmp_path, monkeypatch):
    for k in ("VERCEL", "AARA_HOSTED_DEMO"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "aara.db"))
    with TestClient(app) as c:
        r = c.get("/api/patient")
        assert COOKIE not in r.cookies
        assert c.get("/api/features").json()["deployment"] == {"hostedDemo": False, "uploadsEnabled": True, "storage": "sqlite-volume",
                                                               "notice": None, "sessionTtlSeconds": None}
        assert c.get("/api/health").json()["storage"] == "sqlite-volume"
        up = c.post("/api/prescriptions/upload", params={"filename": "rx.pdf"}, content=PDF, headers={"Content-Type": "application/pdf"})
        assert up.status_code == 200, "uploads still work for the Docker Compose submission"
    assert (tmp_path / "aara.db").exists()


# --------------------------------------------------------------------------
# Per-visitor isolation
# --------------------------------------------------------------------------

def test_each_visitor_gets_an_isolated_synthetic_database(hosted):
    with visitor() as a, visitor() as b:
        a.get("/api/patient")
        b.get("/api/patient")
        sa, sb = a.cookies.get(COOKIE), b.cookies.get(COOKIE)
        assert sa and sb and sa != sb and re.fullmatch(r"[0-9a-f]{32}", sa)
        # Visitor A changes everything a visitor can change.
        a.put("/api/profile/conditions", json={"items": [{"name": "Asthma"}]})
        a.put("/api/patient/preferences", json={"language": "hi-IN"})
        a.post("/api/confirm", json={"medicine_id": "metformin", "explicitly_confirmed": True})
        cid = a.post("/api/ask", json={"text": "I feel dizzy", "language": "en-IN"}).json()["conversationId"]
        d = a.post("/api/prescriptions/demo").json()["prescription"]
        # Visitor B still sees the untouched synthetic seed.
        assert [c["name"] for c in b.get("/api/profile").json()["profile"]["conditions"]] == ["Type 2 diabetes", "Hypertension"]
        assert b.get("/api/patient").json()["language"] == "ta-IN"
        assert all(m["confirmed_at"] is None for m in b.get("/api/medications").json()["medications"])
        assert b.get("/api/conversations/active").json()["conversation"] is None
        assert b.get(f"/api/conversations/{cid}").status_code == 404, "cannot read another visitor's conversation"
        assert b.get(f"/api/prescriptions/{d['id']}").status_code == 404
        assert b.get("/api/prescriptions").json()["prescriptions"] == []
        # Visitor A keeps their own state across requests.
        assert a.get("/api/conversations/active").json()["conversation"]["id"] == cid
    files = sorted(p.name for p in hosted.glob("*.db"))
    assert files == sorted([f"{sa}.db", f"{sb}.db"])
    assert not Path(main.DB_PATH).exists() or "Asthma" not in Path(main.DB_PATH).read_bytes().decode("latin-1"), "nothing in shared storage"


def test_session_cookie_is_httponly_secure_and_lax(hosted):
    with visitor() as c:
        header = c.get("/api/patient").headers["set-cookie"]
    assert header.startswith(f"{COOKIE}=")
    for attr in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", f"Max-Age={hosting.SESSION_TTL_SECONDS}"):
        assert attr.lower() in header.lower(), attr


def test_cookie_set_once_then_reused(hosted):
    with visitor() as c:
        assert "set-cookie" in c.get("/api/patient").headers
        assert "set-cookie" not in c.get("/api/medications").headers


@pytest.mark.parametrize("bad", ["../../etc/passwd", "a" * 31, "A" * 32, "0" * 32 + "/x", "", "zz" * 16])
def test_tampered_cookie_is_replaced_never_used_as_a_path(hosted, bad):
    with visitor() as c:
        r = c.get("/api/patient", headers={"Cookie": f"{COOKIE}={bad}"})  # the tampered value really is sent
        new = r.cookies.get(COOKIE)
        assert new and new != bad and re.fullmatch(r"[0-9a-f]{32}", new)
    assert all(re.fullmatch(r"[0-9a-f]{32}\.db", p.name) for p in hosted.iterdir())
    with pytest.raises(ValueError):
        hosting.session_db_path(bad)


def test_health_and_features_do_not_create_visitor_data(hosted):
    with visitor() as c:
        h = c.get("/api/health")
        f = c.get("/api/features")
    assert "set-cookie" not in h.headers and "set-cookie" not in f.headers
    assert not hosted.exists() or not any(hosted.glob("*.db"))
    assert h.json()["status"] == "ok" and h.json()["storage"] == "temporary-per-visitor"
    dep = f.json()["deployment"]
    assert dep["hostedDemo"] is True and dep["uploadsEnabled"] is False and dep["storage"] == "temporary-per-visitor"
    assert "Do not enter real health information" in dep["notice"] and "temporary" in dep["notice"]
    assert f.json()["apiKeyRequired"] is False


# --------------------------------------------------------------------------
# No uploads of real records on the public demo
# --------------------------------------------------------------------------

def test_uploads_refused_and_nothing_stored(hosted):
    with visitor() as c:
        r = c.post("/api/prescriptions/upload", params={"filename": "real-record.pdf"}, content=PDF, headers={"Content-Type": "application/pdf"})
        assert r.status_code == 403 and "no real medical records are stored" in r.json()["detail"]
        assert c.get("/api/prescriptions").json()["prescriptions"] == []
    assert not any(p.suffix == ".pdf" for p in hosted.rglob("*")), "no document written anywhere"
    assert not (Path(main.DB_PATH).parent / "prescriptions").exists()


def test_synthetic_demo_journey_still_works_in_hosted_mode(hosted):
    with visitor() as c:
        d = c.post("/api/prescriptions/demo").json()["prescription"]
        for i in d["items"]:
            c.put(f"/api/prescriptions/{d['id']}/items/{i['id']}", json={"decision": "rejected" if i["name"] == "Pantoprazole" else "accepted"})
        d = c.get(f"/api/prescriptions/{d['id']}").json()
        r = c.post(f"/api/prescriptions/{d['id']}/activate",
                   json={"confirm": True, "planToken": d["plan"]["planToken"], "acknowledgeClinicianConfirmation": True})
        assert r.status_code == 200 and r.json()["prescription"]["verification"] == "patient_confirmed"
        assert c.post("/api/ask", json={"text": "मेरी अगली दवाई कब है?", "language": "hi-IN"}).json()["intent"] == "next_medication"


# --------------------------------------------------------------------------
# Temporary storage housekeeping
# --------------------------------------------------------------------------

def test_prune_removes_expired_and_caps_sessions(hosted, monkeypatch):
    hosted.mkdir(parents=True)
    old = time.time() - hosting.SESSION_TTL_SECONDS - 60
    expired = [hosted / f"{i:032x}.db" for i in range(3)]
    for p in expired:
        p.write_bytes(b"x")
        os.utime(p, (old, old))
    monkeypatch.setattr(hosting, "MAX_SESSIONS", 2)
    fresh = []
    for i in range(3, 7):
        p = hosted / f"{i:032x}.db"
        p.write_bytes(b"x")
        os.utime(p, (time.time() - (10 - i), time.time() - (10 - i)))
        fresh.append(p)
    (hosted / "not-a-session.txt").write_text("keep")
    assert hosting.prune() == 5
    assert sorted(p.name for p in hosted.glob("*.db")) == sorted(p.name for p in fresh[-2:]), "newest sessions kept"
    assert (hosted / "not-a-session.txt").exists(), "only session files are ever deleted"


def test_new_visitor_triggers_pruning(hosted):
    hosted.mkdir(parents=True)
    stale = hosted / ("f" * 32 + ".db")
    stale.write_bytes(b"x")
    old = time.time() - hosting.SESSION_TTL_SECONDS - 60
    os.utime(stale, (old, old))
    with visitor() as c:
        c.get("/api/patient")
    assert not stale.exists()


# --------------------------------------------------------------------------
# vercel.json (current `services` schema) and Docker Compose coexistence
# --------------------------------------------------------------------------

def test_vercel_json_services_and_routing():
    cfg = json.loads((ROOT / "vercel.json").read_text())
    assert cfg["$schema"] == "https://openapi.vercel.sh/vercel.json"
    assert "experimentalServices" not in cfg, "the deprecated model is rejected for new projects"
    assert set(cfg["services"]) == {"frontend", "backend"}
    for name in cfg["services"]:
        assert re.fullmatch(r"[a-z]([a-z_-]*[a-z])?", name), "service names must be lowercase"
    fe, be = cfg["services"]["frontend"], cfg["services"]["backend"]
    assert fe["root"] == "frontend/" and fe["framework"] == "vite" and fe["outputDirectory"] == "dist"
    assert fe["rewrites"] == [{"source": "/(.*)", "destination": "/index.html"}], "SPA deep links resolve inside the frontend service"
    assert be["root"] == "backend/" and be["framework"] == "fastapi" and be["entrypoint"] == "main:app"
    assert not ({"routePrefix", "memory", "maxDuration"} & (set(fe) | set(be)))
    for key in ("buildCommand", "outputDirectory", "framework", "functions", "installCommand"):
        assert key not in cfg, f"{key} belongs inside a service when `services` is used"
    rewrites = cfg["rewrites"]
    assert [r["destination"] for r in rewrites] == [{"service": "backend"}, {"service": "backend"}, {"service": "frontend"}]
    assert [r["source"] for r in rewrites] == ["/api", "/api/(.*)", "/(.*)"], "API first, catch-all last (first match wins)"


def test_entrypoint_and_dependencies_match_the_backend():
    assert hasattr(main, "app"), "main:app exists"
    reqs = (ROOT / "backend" / "requirements.txt").read_text()
    assert re.search(r"^fastapi==", reqs, re.M), "FastAPI is detected from backend/requirements.txt"
    assert all(r.path.startswith("/api") for r in app.routes if hasattr(r, "methods") and r.path not in ("/docs", "/redoc", "/openapi.json",
                                                                                                          "/docs/oauth2-redirect")), \
        "Vercel forwards the original path, so every route must already carry the /api prefix"


def test_frontend_uses_same_origin_api():
    for src in (ROOT / "frontend" / "src").glob("*.ts*"):
        text = src.read_text()
        assert not re.search(r"fetch\(\s*['\"`]https?://", text), f"{src.name}: API calls must be relative (same HTTPS domain)"


def test_docker_compose_files_untouched_by_vercel_config():
    compose = (ROOT / "docker-compose.yml").read_text()
    assert "vercel" not in compose.lower() and "AARA_HOSTED_DEMO" not in compose
    assert "proxy_pass http://backend:8000/api/;" in (ROOT / "frontend" / "nginx.conf").read_text()
    assert ".vercel/" in (ROOT / ".gitignore").read_text(), "Vercel CLI state is never committed"


# --------------------------------------------------------------------------
# Concurrency safety (deterministic: the racy interleavings are forced, not hoped for)
# --------------------------------------------------------------------------

def test_concurrent_seeding_cannot_duplicate_or_fail(tmp_path):
    """Two first requests both read 'empty' and both seed: the second must be a harmless no-op."""
    import sqlite3
    import schedule
    path = tmp_path / "race.db"
    a, b = sqlite3.connect(path, timeout=10), sqlite3.connect(path, timeout=10)
    schedule.create_tables(a)
    a.commit()
    real_execute_check = "SELECT 1 FROM medications WHERE patient_id=? LIMIT 1"
    # Both connections observe the empty table before either inserts (the race window).
    assert a.execute(real_execute_check, ("meenakshi",)).fetchone() is None
    assert b.execute(real_execute_check, ("meenakshi",)).fetchone() is None
    schedule.seed_baseline(a, "meenakshi", main.MEDICATIONS, "t1")
    a.commit()

    class StaleRead:  # b's stale view: it still believes the table is empty
        def __init__(self, conn): self.conn = conn
        def execute(self, sql, params=()):
            if sql == real_execute_check:
                return self.conn.execute("SELECT 1 WHERE 0")
            return self.conn.execute(sql, params)
    schedule.seed_baseline(StaleRead(b), "meenakshi", main.MEDICATIONS, "t2")  # must not raise IntegrityError
    b.commit()
    rows = a.execute("SELECT id, created_at FROM medications ORDER BY id").fetchall()
    assert [r[0] for r in rows] == ["amlodipine", "atorvastatin", "metformin"] and {r[1] for r in rows} == {"t1"}, "first seed wins, no duplicates"


def test_parallel_first_requests_in_one_new_session(hosted):
    """A fresh visitor's browser fires several requests at once; all succeed and seed exactly once."""
    import secrets
    from concurrent.futures import ThreadPoolExecutor
    sid = secrets.token_hex(16)

    def hit(path):
        with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as c:
            r = c.get(path, headers={"Cookie": f"{COOKIE}={sid}"})  # explicit header: the same visitor every time
            return r.status_code, r.json()

    paths = ["/api/medications", "/api/profile", "/api/patient", "/api/conversations/active", "/api/prescriptions"] * 4
    with ThreadPoolExecutor(10) as ex:
        results = list(ex.map(hit, paths))
    assert [code for code, _ in results] == [200] * len(paths)
    for (code, body), path in zip(results, paths):
        if path == "/api/medications":
            assert [m["id"] for m in body["medications"]] == ["amlodipine", "metformin", "atorvastatin"]
    assert [p.name for p in hosted.glob("*.db")] == [f"{sid}.db"], "one visitor, one database file"


def test_prune_tolerates_files_deleted_by_a_concurrent_prune(hosted, monkeypatch):
    hosted.mkdir(parents=True)
    old = time.time() - hosting.SESSION_TTL_SECONDS - 60
    files = [hosted / f"{i:032x}.db" for i in range(4)]
    for p in files:
        p.write_bytes(b"x")
        os.utime(p, (old, old))
    real_stat = Path.stat
    vanished = files[1]

    def racing_stat(self, *a, **k):
        if self == vanished and os.path.exists(self):
            os.unlink(self)  # another visitor's prune removed it between glob() and stat()
        return real_stat(self, *a, **k)
    monkeypatch.setattr(Path, "stat", racing_stat)
    hosting.prune()  # must not raise
    assert not any(hosted.glob("*.db"))


def test_session_ids_are_cryptographically_random(hosted, monkeypatch):
    import secrets
    calls = []
    real = secrets.token_hex
    monkeypatch.setattr(main.secrets, "token_hex", lambda n: calls.append(n) or real(n))
    with visitor() as c:
        sid = c.get("/api/patient").cookies.get(COOKIE)
    assert calls == [16] and len(sid) == 32, "128-bit id from the OS CSPRNG (secrets module)"
    ids = set()
    for _ in range(50):
        with visitor() as c:
            ids.add(c.get("/api/patient").cookies.get(COOKIE))
    assert len(ids) == 50


def test_conversation_id_from_another_visitor_cannot_be_continued(hosted):
    with visitor() as a, visitor() as b:
        cid = a.post("/api/ask", json={"text": "I feel dizzy", "language": "en-IN"}).json()["conversationId"]
        r = b.post("/api/ask", json={"text": "since morning", "language": "en-IN", "conversationId": cid}).json()
        assert r["conversationId"] != cid and r["intent"] == "unknown", "B cannot drive A's conversation"
        assert b.post(f"/api/conversations/{cid}/cancel", json={}).status_code == 404
        assert a.get(f"/api/conversations/{cid}").json()["conversation"]["status"] == "active", "A's conversation untouched"
