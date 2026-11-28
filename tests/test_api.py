"""API tests: authentication, role-based access, decisions and the tamper-evident audit chain.

Uses a throwaway SQLite database with hand-made shipment rows, so it runs without trained models.
"""

import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CARGOLENS_APP_DIR", str(tmp_path))
    monkeypatch.setenv("CARGOLENS_SECRET", "test-secret-key-that-is-long-enough-for-hs256")  # gitleaks:allow (test-only key)
    monkeypatch.setenv("CARGOLENS_SIMULATION", "1")
    from cargolens.api import config, db as dbm
    config.get_settings.cache_clear()
    dbm._engine = None
    dbm._Session = None
    from cargolens.api import main
    importlib.reload(main)
    from cargolens.api.security import hash_password
    dbm.create_all()
    s = dbm.session()
    for u, role in (("officer", "officer"), ("auditor", "auditor"), ("supervisor", "supervisor")):
        s.add(dbm.User(username=u, display_name=u.title(), role=role, password_hash=hash_password("pw-" + u)))
    for i, (score, band, irregular) in enumerate([(91, "high", True), (40, "medium", False), (3, "low", False)]):
        sid = f"CL-T{i}"
        s.add(dbm.Shipment(
            id=sid, arrival_date="2026-11-20", container_id=f"CLXU00000{i}0", origin="Valdoria",
            regime="commercial_import", declared_summary="Smartphones (10 cartons)", risk_score=score,
            risk_probability=score / 100, band=band, status="pending", top_flags=[],
            record={"declaration": {"total_customs_value_usd": 1000.0}, "shipper": {"name": "S"}, "consignee": {"name": "C"}},
            analysis={"flags": [], "weight": {"evidence": {"difference_pct": 0.0, "declared_kg": 1000}}},
            risk={"risk_score": score}))
        s.add(dbm.GroundTruth(shipment_id=sid, data={"is_irregular": irregular, "irregularity_type": "concealment" if irregular else "clean",
                                                      "explanation": "x", "revenue_at_risk_usd": 0, "prohibited_goods": irregular,
                                                      "concealment_bbox": None}))
    s.commit()
    s.close()
    from cargolens.api.ratelimit import limiter
    limiter._fails.clear()
    with TestClient(main.app, headers={"X-CargoLens-CSRF": "1"}) as c:
        yield c


def login(c, user):
    r = c.post("/api/auth/login", json={"username": user, "password": "pw-" + user})
    assert r.status_code == 200
    return r


def test_requires_sign_in(client):
    assert client.get("/api/queue").status_code == 401


def test_wrong_password_rejected(client):
    assert client.post("/api/auth/login", json={"username": "officer", "password": "nope"}).status_code == 401


def test_session_cookie_is_httponly_and_strict(client):
    r = login(client, "officer")
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_queue_sorted_by_risk(client):
    login(client, "officer")
    items = client.get("/api/queue").json()["items"]
    assert [i["risk_score"] for i in items] == [91, 40, 3]


def test_officer_cannot_open_dashboard_or_audit(client):
    login(client, "officer")
    assert client.get("/api/stats").status_code == 403
    assert client.get("/api/audit").status_code == 403


def test_auditor_cannot_decide(client):
    login(client, "auditor")
    assert client.post("/api/shipments/CL-T0/decision", json={"action": "clear"}).status_code == 403


def test_inspection_returns_simulated_outcome_and_is_audited(client):
    login(client, "officer")
    r = client.post("/api/shipments/CL-T0/decision", json={"action": "inspect", "note": "dense block at doors"}).json()
    assert r["status"] == "finding" and r["outcome"]["simulated"] is True
    assert client.post("/api/shipments/CL-T0/decision", json={"action": "clear"}).status_code == 409   # no double decisions
    login(client, "auditor")
    log = client.get("/api/audit").json()
    assert any(e["action"] == "inspect" and e["note"] == "dense block at doors" for e in log)
    assert client.get("/api/audit/verify").json()["valid"] is True


def test_audit_chain_detects_tampering(client):
    login(client, "officer")
    client.post("/api/shipments/CL-T1/decision", json={"action": "clear", "note": "routine"})
    client.post("/api/shipments/CL-T2/decision", json={"action": "clear", "note": "routine"})
    from cargolens.api import db as dbm
    s = dbm.session()
    entry = s.query(dbm.AuditEntry).filter_by(shipment_id="CL-T1", action="clear").one()
    entry.note = "edited after the fact"          # someone quietly rewrites history
    s.commit()
    s.close()
    login(client, "auditor")
    v = client.get("/api/audit/verify").json()
    assert v["valid"] is False and v["broken_at_id"] == entry.id


def test_ground_truth_never_in_shipment_payload(client):
    login(client, "officer")
    body = client.get("/api/shipments/CL-T0").text
    assert "is_irregular" not in body and "irregularity_type" not in body


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp


def test_post_without_csrf_header_rejected(client):
    r = client.post("/api/auth/login", json={"username": "officer", "password": "pw-officer"},
                    headers={"X-CargoLens-CSRF": ""})
    assert r.status_code == 403


def test_login_throttled_after_repeated_failures(client):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "officer", "password": "wrong"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "officer", "password": "pw-officer"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0   # even the right password waits


def test_failed_logins_are_audited(client):
    client.post("/api/auth/login", json={"username": "mallory", "password": "guess"})
    login(client, "auditor")
    assert any(e["action"] == "login_failed" and e["user"] == "mallory" for e in client.get("/api/audit").json())


def test_logout_revokes_the_session_cookie(client):
    login(client, "officer")
    stolen = client.cookies.get("cargolens_session")
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.set("cargolens_session", stolen)          # attacker replays the copied cookie
    assert client.get("/api/queue").status_code == 401


def test_malformed_shipment_id_rejected(client):
    login(client, "officer")
    assert client.get("/api/shipments/..%2F..%2Fetc").status_code == 404
    assert client.get("/api/shipments/CL-T0/layers/..%2Fsecret").status_code == 404


def test_queue_rejects_invalid_paging(client):
    login(client, "officer")
    assert client.get("/api/queue?limit=-1").status_code == 422
    assert client.get("/api/queue?offset=-5").status_code == 422
    assert client.get("/api/queue?limit=2").json()["total"] == 3
