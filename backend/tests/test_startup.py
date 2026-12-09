"""Startup, no-key and Docker-configuration tests (Phase 1 hackathon compliance)."""
import json
import logging
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
from main import app

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
FAKE_SECRET = "sk-test-DO-NOT-LEAK-7f3a9c"
ASK_MED = "என் அடுத்த மாத்திரை எப்போ?"
ASK_DIZZY = "எனக்கு லைட்டா தல சுத்துற மாதிரி இருக்கு"


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """A brand-new volume path (directory does not exist yet) and no optional env vars."""
    for name in [spec["env"] for spec in config.OPTIONAL_INTEGRATIONS.values()]:
        monkeypatch.delenv(name, raising=False)
    db_path = tmp_path / "new-volume" / "aara.db"
    monkeypatch.setattr("main.DB_PATH", str(db_path))
    return db_path


def test_startup_initializes_fresh_database_without_env(fresh):
    assert not fresh.exists()
    with TestClient(app) as client:
        assert fresh.exists()
        health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["database"] == "ready" and health["api_key_required"] is False
    assert health["demoData"] == {"patient": "meenakshi", "medications": 3, "synthetic": True, "activeMedications": 3}


def test_health_reports_degraded_when_database_unavailable(tmp_path, monkeypatch):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    monkeypatch.setattr("main.DB_PATH", str(blocker / "aara.db"))
    from main import health
    assert health()["status"] == "degraded" and health()["database"] == "unavailable"


def test_synthetic_demo_data_available_immediately(fresh):
    with TestClient(app) as client:
        meds = client.get("/api/medications").json()
        patient = client.get("/api/patient").json()
    assert patient["demo"] is True and patient["id"] == "meenakshi"
    assert [(m["name"], m["strength"], m["time"]) for m in meds["medications"]] == [
        ("Amlodipine", "5 mg", "08:00"), ("Metformin", "500 mg", "13:00"), ("Atorvastatin", "10 mg", "20:00")]
    assert all(m["confirmed_at"] is None for m in meds["medications"])


def test_feature_messages_without_credentials(fresh):
    with TestClient(app) as client:
        data = client.get("/api/features").json()
    assert data["apiKeyRequired"] is False
    for name in config.BUILT_IN_FEATURES:
        assert data["features"][name]["available"] is True and data["features"][name]["requiresCredentials"] is False
    ai = data["features"]["ai_language_assistant"]
    assert ai["optional"] is True and ai["credentialsConfigured"] is False and ai["available"] is False
    assert "GEMINI_API_KEY not set" in ai["message"] and "without any API key" in ai["message"]


def test_optional_key_is_never_exposed(fresh, monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_SECRET)
    with caplog.at_level(logging.INFO):
        with TestClient(app) as client:
            bodies = [client.get(u).text for u in ("/api/health", "/api/features", "/api/patient", "/api/medications",
                                                     "/api/conversations/active", "/openapi.json")]
            bodies.append(client.post("/api/ask", json={"text": ASK_MED}).text)
            bodies.append(client.post("/api/ask", json={"text": ASK_DIZZY}).text)
            features = client.get("/api/features").json()["features"]["ai_language_assistant"]
    assert features["credentialsConfigured"] is True
    for body in bodies:
        assert FAKE_SECRET not in body
    assert FAKE_SECRET not in caplog.text
    assert "GEMINI_API_KEY=set" in caplog.text  # only presence is logged
    assert "Synthetic demo data ready" in caplog.text


def test_startup_log_without_key(fresh, caplog):
    with caplog.at_level(logging.INFO):
        with TestClient(app):
            pass
    assert "no-key synthetic demo mode" in caplog.text and "GEMINI_API_KEY=not set" in caplog.text


def test_no_key_medication_workflow(fresh):
    with TestClient(app) as client:
        r = client.post("/api/ask", json={"text": ASK_MED}).json()
        assert r["intent"] == "next_medication" and r["mode"] == "no-key-demo"
        assert r["reply"].startswith("வணக்கம் மீனாட்சி அம்மா!") and r["speech"]
        assert client.post("/api/confirm", json={"medicine_id": r["medicine_id"], "explicitly_confirmed": True}).status_code == 200


def test_no_key_symptom_workflow(fresh):
    with TestClient(app) as client:
        r = client.post("/api/ask", json={"text": ASK_DIZZY}).json()
        cid = r["conversationId"]
        assert r["conversationStatus"] == "active" and r["questionType"] == "onset"
        r = client.post("/api/ask", json={"text": "அரை மணி நேரமா", "conversationId": cid}).json()
        assert r["questionType"] == "red_flags"
        r = client.post("/api/ask", json={"text": "இல்லை", "conversationId": cid}).json()
        assert r["questionType"] == "save_summary" and r["mode"] == "no-key-demo"
        r = client.post("/api/ask", json={"text": "நெஞ்சு வலிக்குது"}).json()
        assert r["safetyLevel"] == "urgent"


# --------------------------------------------------------------------------
# Docker / port configuration (static checks; the live check is scripts/verify-docker.sh)
# --------------------------------------------------------------------------

def _read(path):
    if not path.exists():
        pytest.skip(f"{path} not present (e.g. inside the backend image)")
    return path.read_text()


def test_compose_runs_without_env_file_or_keys():
    compose = _read(ROOT / "docker-compose.yml")
    assert "env_file" not in compose, "compose must not require a .env file"
    assert not re.search(r"\$\{[A-Z_]+:?\?", compose), "no required (${VAR:?}) variables"
    for var in re.findall(r"\$\{([A-Z_]+)", compose):
        assert re.search(r"\$\{" + var + r":-", compose), f"{var} must have a default"
    assert "AARA_DB_PATH=/data/aara.db" in compose and "aara_data:/data" in compose


def test_frontend_port_is_consistent():
    compose = _read(ROOT / "docker-compose.yml")
    assert '"${AARA_PORT:-3000}:3000"' in compose          # default host port 3000
    nginx = _read(FRONTEND / "nginx.conf")
    assert "listen 3000;" in nginx and "EXPOSE 3000" in _read(FRONTEND / "Dockerfile")
    assert "proxy_pass http://backend:8000/api/;" in nginx
    assert '"--port", "8000"' in _read(BACKEND / "Dockerfile")
    assert "port: 3000" in _read(FRONTEND / "vite.config.ts") and "127.0.0.1:8000" in _read(FRONTEND / "vite.config.ts")


def test_health_endpoints_configured():
    compose = _read(ROOT / "docker-compose.yml")
    assert "http://localhost:8000/api/health" in compose and "http://127.0.0.1:3000/healthz" in compose
    assert "condition: service_healthy" in compose
    assert "location = /healthz" in _read(FRONTEND / "nginx.conf")


def test_dockerignore_keeps_host_files_and_secrets_out():
    backend = _read(BACKEND / ".dockerignore")
    frontend = _read(FRONTEND / ".dockerignore")
    for entry in (".venv/", "*.db", ".env"):
        assert entry in backend
    for entry in ("node_modules/", "dist/", ".env"):
        assert entry in frontend


def test_pdf_library_is_used_only_by_the_local_extractor():
    users = [src.name for src in BACKEND.glob("*.py") if re.search(r"^\s*(?:from|import)\s+pypdf\b", src.read_text(), re.M)]
    assert users == ["documents.py"]
    text = _read(BACKEND / "documents.py")
    assert not re.search(r"^(?:from|import)\s+pypdf", text, re.M), "imported lazily, inside the extractor"


def test_no_paid_or_network_dependencies():
    reqs = {l.split("==")[0].strip().lower() for l in _read(BACKEND / "requirements.txt").splitlines() if l.strip()}
    # pypdf (Sprint 2): pure-Python, offline PDF text extraction; no network access.
    assert reqs == {"fastapi", "uvicorn", "pydantic", "google-genai", "pypdf"}
    pkg = json.loads(_read(FRONTEND / "package.json"))
    assert set(pkg["dependencies"]) == {"react", "react-dom"}
    network = r"(?:import|from)\s+(?:requests|httpx|openai|anthropic|google)\b"
    for src in list(BACKEND.glob("*.py")):
        text = src.read_text()
        if src.name == "ai_providers.py":
            # The only external-AI module: google.genai may be imported, but only lazily inside a function,
            # so startup (and the default local provider) never loads it.
            assert not re.search(r"^" + network, text, re.M), "google.genai must not be imported at module level"
            assert not re.search(r"(?:import|from)\s+(?:requests|httpx|openai|anthropic)\b", text)
            continue
        if src.name == "symptom_ai.py":
            # Experimental symptom understanding: the openai SDK only, lazily inside a function (off by default).
            assert not re.search(r"^" + network, text, re.M), "openai must not be imported at module level"
            assert not re.search(r"(?:import|from)\s+(?:requests|httpx|anthropic|google)\b", text)
            continue
        assert not re.search(r"^\s*" + network, text, re.M), src.name
    for src in list((FRONTEND / "src").glob("*.ts*")) + [FRONTEND / "index.html"]:
        assert not re.search(r"https?://(?!localhost|127\.0\.0\.1)", src.read_text()), f"external URL in {src.name}"


def test_env_example_documents_optional_only():
    text = _read(ROOT / ".env.example")
    assert "NO environment variables or API keys" in text
    assert not re.search(r"^[A-Z_]+=", text, re.M), "all settings in .env.example must be commented out"


def test_no_key_hindi_workflows(fresh):
    with TestClient(app) as client:
        assert client.put("/api/patient/preferences", json={"language": "hi-IN"}).json()["language"] == "hi-IN"
        r = client.post("/api/ask", json={"text": "मेरी अगली दवाई कब लेनी है?", "language": "hi-IN"}).json()
        assert r["intent"] == "next_medication" and r["mode"] == "no-key-demo" and r["reply"].startswith("नमस्ते मीनाक्षी जी!")
        r = client.post("/api/ask", json={"text": "मुझे चक्कर आ रहे हैं", "language": "hi-IN"}).json()
        cid = r["conversationId"]
        r = client.post("/api/ask", json={"text": "आधे घंटे से", "language": "hi-IN", "conversationId": cid}).json()
        assert r["questionType"] == "red_flags"
        r = client.post("/api/ask", json={"text": "सीने में दर्द है", "language": "hi-IN", "conversationId": cid}).json()
        assert r["safetyLevel"] == "urgent"


def test_no_key_profile_seeded_on_fresh_volume(fresh):
    with TestClient(app) as client:
        data = client.get("/api/profile").json()
        assert data["synthetic"] is True and data["profile"]["allergies"]["status"] == "unknown"
        assert client.get("/api/health").json()["database"] == "ready"
        r = client.post("/api/ask", json={"text": "When is my next doctor appointment?", "language": "en-IN"}).json()
        assert r["intent"] == "profile_appointments" and r["mode"] == "no-key-demo"


def test_nginx_allows_prescription_uploads_up_to_backend_limit():
    import prescriptions
    nginx = _read(FRONTEND / "nginx.conf")
    m = re.search(r"client_max_body_size\s+(\d+)m;", nginx)
    assert m and int(m.group(1)) * 1024 * 1024 > prescriptions.MAX_UPLOAD_BYTES


def test_no_key_prescription_demo_on_fresh_volume(fresh):
    with TestClient(app) as client:
        d = client.post("/api/prescriptions/demo").json()["prescription"]
        assert d["synthetic"] and d["status"] == "draft" and d["verification"] == "unverified"
        assert client.get("/api/health").json()["database"] == "ready"
