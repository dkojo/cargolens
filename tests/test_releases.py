"""Risk releases: added beside the baseline, served only after the gate, and recorded with every decision."""

import gzip
import hashlib
import importlib
import json

import pytest
from fastapi.testclient import TestClient

N = 40          # shipments; every fifth one is irregular
IRREGULAR = {i for i in range(N) if i % 5 == 0}


def probability(i: int, good: bool = True) -> float:
    if good:
        return round(0.9 - i / 1000 if i in IRREGULAR else 0.3 - i / 1000, 4)
    return round(0.1 + i / 1000 if i in IRREGULAR else 0.5 + i / 1000, 4)      # ranks the irregular ones last


def release(version="r2", good=True, shift=0.01, **change) -> tuple[bytes, str]:
    rows = []
    for i in range(N):
        p = round(probability(i, good) + shift, 4)
        rows.append({"id": f"CL-T{i}", "risk_probability": p, "risk_score": round(p * 100),
                     "band": "high" if p > 0.8 else "low", "risk": {"risk_score": round(p * 100), "top_factors": [1], "all_factors": [1]}})
    rows[0].update(change)
    raw = gzip.compress(json.dumps({"version": version, "card": {}, "rows": rows}).encode(), mtime=0)
    return raw, hashlib.sha256(raw).hexdigest()


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CARGOLENS_APP_DIR", str(tmp_path))
    monkeypatch.setenv("CARGOLENS_SECRET", "test-secret-key-that-is-long-enough-for-hs256")  # gitleaks:allow (test-only key)
    monkeypatch.delenv("CARGOLENS_RISK_MODEL", raising=False)
    from cargolens.api import config, db as dbm
    from cargolens.api.ratelimit import limiter
    from cargolens.api.security import hash_password
    config.get_settings.cache_clear()
    dbm._engine = dbm._Session = None
    limiter._fails.clear()
    dbm.create_all()
    s = dbm.session()
    for u, role in (("officer", "officer"), ("auditor", "auditor")):
        s.add(dbm.User(username=u, display_name=u, role=role, password_hash=hash_password("pw-" + u)))
    for i in range(N):
        p = probability(i)
        s.add(dbm.Shipment(
            id=f"CL-T{i}", arrival_date="2026-11-20", container_id=f"CLXU{i:07d}", origin="Valdoria", regime="commercial_import",
            declared_summary="Pumps", risk_score=round(p * 100), risk_probability=p, band="high" if p > 0.8 else "low",
            status="pending", top_flags=[],
            record={"declaration": {"total_customs_value_usd": 1.0}, "shipper": {"name": "S"}, "consignee": {"name": "C"}},
            analysis={"flags": [], "weight": {"evidence": {"difference_pct": 0.0, "declared_kg": 1}}},
            risk={"risk_score": round(p * 100)}))
        s.add(dbm.GroundTruth(shipment_id=f"CL-T{i}", data={"is_irregular": i in IRREGULAR, "irregularity_type": "x", "explanation": "x"}))
    s.commit()
    yield s
    s.close()
    config.get_settings.cache_clear()
    dbm._engine = dbm._Session = None


def serve(monkeypatch, version=""):
    """A pod that serves this model, on the shared database."""
    monkeypatch.setenv("CARGOLENS_RISK_MODEL", version)
    from cargolens.api import config, main
    config.get_settings.cache_clear()
    importlib.reload(main)
    return TestClient(main.app, headers={"X-CargoLens-CSRF": "1"})


def sign_in(c, user="officer"):
    assert c.post("/api/auth/login", json={"username": user, "password": "pw-" + user}).status_code == 200


def load(db, *a, **kw):
    from cargolens.api.risk_release import load_release
    raw, sha = release(*a, **kw)
    return load_release(db, raw, kw.get("version", "r2"), sha)


def test_release_is_added_without_touching_the_baseline(env, monkeypatch):
    assert load(env) == N and load(env) == 0          # a second load changes nothing
    with serve(monkeypatch) as c:
        sign_in(c)
        body = c.get("/api/queue").json()
        assert body["risk_model"] == "baseline" and body["items"][0]["risk_score"] == 90


@pytest.mark.parametrize("change", [{"risk_probability": float("nan")}, {"risk_probability": 1.2}, {"risk_score": 5},
                                    {"band": "urgent"}, {"risk": {"top_factors": []}}, {"id": "CL-T1"}, {"id": "CL-OTHER"}])
def test_malformed_release_is_refused_whole(env, change):
    from cargolens.api.db import ModelScore, RiskRelease
    from cargolens.api.risk_release import ReleaseError
    with pytest.raises(ReleaseError):
        load(env, **change)
    assert not env.query(RiskRelease).count() and not env.query(ModelScore).count()


def test_a_version_name_cannot_be_reused_for_other_scores(env):
    from cargolens.api.risk_release import ReleaseError
    load(env)
    with pytest.raises(ReleaseError, match="different file"):
        load(env, shift=0.02)


@pytest.mark.parametrize("name", ["baseline", "R2", "../r2", "", "r" * 40])
def test_bad_version_names_are_refused(env, name):
    from cargolens.api.risk_release import ReleaseError, load_release
    with pytest.raises(ReleaseError):
        load_release(env, *([release(name)[0], name, "0" * 64]))


def test_pod_refuses_to_start_with_an_unapproved_or_missing_model(env, monkeypatch):
    load(env)
    for version, why in (("r2", "not approved"), ("r9", "not loaded")):
        with pytest.raises(RuntimeError, match=why), serve(monkeypatch, version):
            pass


def test_gate_approves_a_good_model_and_audits_it(env, monkeypatch):
    from cargolens.api import gate
    load(env)
    report = gate.run(env, "r2")
    assert report["passed"] and report["auc"] == 1.0
    with serve(monkeypatch, "r2") as c:
        sign_in(c, "auditor")
        assert c.get("/api/meta").json()["risk_model"] == "r2"
        assert any(e["action"] == "model_approved" for e in c.get("/api/audit").json())
        assert c.get("/api/audit/verify").json()["valid"]


def test_gate_rejects_a_worse_model(env, monkeypatch):
    from cargolens.api import gate
    load(env, good=False)
    report = gate.run(env, "r2")
    assert not report["passed"] and not report["checks"]["auc"] and not report["checks"]["detection"]
    with pytest.raises(RuntimeError), serve(monkeypatch, "r2"):
        pass


def test_audit_page_names_the_model_and_why_it_was_rejected(env, monkeypatch):
    from cargolens.api import gate
    load(env, good=False)
    load(env, version="r3")
    gate.run(env, "r2")
    gate.run(env, "r3")
    with serve(monkeypatch, "r3") as c:
        sign_in(c)
        assert c.post("/api/shipments/CL-T0/decision", json={"action": "inspect", "note": "n", "risk_model": "r3"}).status_code == 200
        sign_in(c, "auditor")
        everything = c.get("/api/audit").json()
        verdicts = c.get("/api/audit?models=true").json()
    assert [(e["action"], e["detail"]["risk_model"]) for e in verdicts] == [("model_approved", "r3"), ("model_rejected", "r2")]
    rejected = verdicts[1]["detail"]
    assert not rejected["checks"]["auc"] and rejected["auc"] < rejected["baseline_auc"] and len(rejected["sha256"]) == 64
    decision = next(e for e in everything if e["action"] == "inspect")
    assert decision["detail"] == {"risk_model": "r3", "risk_score": 91, "band": "high"}      # not the simulated outcome
    assert all(e["detail"] == {} for e in everything if e["action"] == "login")              # not the IP address


def test_gate_command_fails_for_a_rejected_or_missing_model(env):
    from cargolens.api import gate
    gate.main([])                                     # the baseline needs no gate
    with pytest.raises(SystemExit, match="not loaded"):
        gate.main(["--model", "r2"])
    load(env, good=False)
    with pytest.raises(SystemExit, match="Rejected"):
        gate.main(["--model", "r2"])


def test_auc_matches_scikit_learn_including_ties():
    from random import Random

    from sklearn.metrics import roc_auc_score

    from cargolens.api.gate import auc
    r = Random(1)
    y = [int(r.random() < 0.3) for _ in range(300)]
    s = [round(r.random() + 0.2 * v, 1) for v in y]   # many ties
    assert auc(y, s) == pytest.approx(roc_auc_score(y, s))


def test_release_scores_order_the_queue_filters_rank_and_dashboard(env, monkeypatch):
    from cargolens.api import gate
    from cargolens.api.db import User
    from cargolens.api.security import hash_password
    load(env, shift=0.05)
    gate.run(env, "r2")
    env.add(User(username="supervisor", display_name="S", role="supervisor", password_hash=hash_password("pw-supervisor")))
    env.commit()
    with serve(monkeypatch, "r2") as c:
        sign_in(c, "supervisor")
        body = c.get("/api/queue").json()
        assert body["total"] == N and [i["risk_score"] for i in body["items"][:2]] == [95, 94]
        assert c.get("/api/queue?band=high").json()["total"] == len(IRREGULAR)
        d = c.get("/api/shipments/CL-T0").json()
        assert (d["risk_model"], d["risk_score"], d["risk"]["risk_score"], d["rank"]) == ("r2", 95, 95, 1)
        assert c.get("/api/stats").json()["bands"]["high"] == len(IRREGULAR)


def test_decision_records_the_model_the_officer_saw(env, monkeypatch):
    from cargolens.api import gate
    load(env, shift=0.05)
    gate.run(env, "r2")
    # The page came from an r2 pod; a baseline pod handles the decision, as can happen during a canary
    with serve(monkeypatch) as c:
        sign_in(c)
        r = c.post("/api/shipments/CL-T0/decision", json={"action": "inspect", "risk_model": "r2"}).json()
        assert {k: r["history"][-1]["payload"][k] for k in ("risk_model", "risk_score")} == {"risk_model": "r2", "risk_score": 95}
        assert c.post("/api/shipments/CL-T1/decision", json={"action": "clear", "risk_model": "r9"}).status_code == 409
        r = c.post("/api/shipments/CL-T1/decision", json={"action": "clear"}).json()      # older page: the pod's own model
        assert r["history"][-1]["payload"]["risk_model"] == "baseline"


def test_a_withdrawn_model_cannot_be_decided_on(env, monkeypatch):
    from cargolens.api.db import RiskRelease
    load(env)
    env.get(RiskRelease, "r2").approved = False
    env.commit()
    with serve(monkeypatch) as c:
        sign_in(c)
        assert c.post("/api/shipments/CL-T0/decision", json={"action": "clear", "risk_model": "r2"}).status_code == 409


def test_missing_scores_are_an_error_not_a_shorter_queue(env, monkeypatch):
    from cargolens.api import gate
    from cargolens.api.db import ModelScore
    load(env)
    gate.run(env, "r2")
    with serve(monkeypatch, "r2") as c:
        sign_in(c)
        env.delete(env.get(ModelScore, ("r2", "CL-T3")))
        env.commit()
        assert c.get("/api/queue").status_code == 503 and c.get("/api/shipments/CL-T3").status_code == 503


def test_metrics_use_route_templates_and_never_shipment_ids(env, monkeypatch):
    from prometheus_client import generate_latest
    with serve(monkeypatch) as c:
        sign_in(c)
        c.get("/api/shipments/CL-T7")
        c.request("MADEUP", "/api/health")
        c.get("/metrics")                             # not served on the app's port
    text = generate_latest().decode()
    assert 'route="/api/shipments/{sid}"' in text and "CL-T7" not in text and "MADEUP" not in text
    assert 'cargolens_risk_model_info{risk_model="baseline"}' in text


def test_loader_gates_the_first_release_but_not_later_ones(env, tmp_path):
    from cargolens.api import audit
    from cargolens.api.db import RiskRelease
    from cargolens.api.loader import add_release
    add_release(*_args(release()))
    env.expire_all()
    assert env.get(RiskRelease, "r2").approved        # nobody has signed in: the Rollout would skip its steps
    with pytest.raises(SystemExit, match="rejected by the gate"):
        add_release(*_args(release("r3", good=False), "r3"))
    audit.append(env, "officer", "officer", "(auth)", "login")
    env.commit()
    add_release(*_args(release("r4"), "r4"))
    assert not env.get(RiskRelease, "r4").approved    # left to the canary's gate


def _args(made, version="r2"):
    raw, sha = made
    return raw, version, sha


def test_release_file_is_found_by_checksum_only(tmp_path, monkeypatch):
    from cargolens.api.loader import fetch_release
    monkeypatch.setenv("CARGOLENS_BUNDLE_ROOT", str(tmp_path))
    raw, sha = release()
    (tmp_path / "releases").mkdir()
    (tmp_path / "releases" / f"risk-{sha[:16]}.json.gz").write_bytes(raw)
    assert fetch_release("data/bundle", sha, tmp_path) == raw
    for bad in ("0" * 64, "../../x", ""):
        with pytest.raises(SystemExit):
            fetch_release("data/bundle", bad, tmp_path)


def test_release_comes_from_beside_the_bundle_in_s3(tmp_path, monkeypatch):
    import boto3

    from cargolens.api.loader import fetch_release
    raw, sha = release()
    seen = {}

    class S3:
        def download_file(self, bucket, key, dest, ExtraArgs):
            seen.update(bucket=bucket, key=key, owner=ExtraArgs["ExpectedBucketOwner"])
            with open(dest, "wb") as fh:
                fh.write(raw)

    monkeypatch.setenv("CARGOLENS_BUNDLE_BUCKET_OWNER", "111122223333")
    monkeypatch.setattr(boto3, "client", lambda name: S3())
    assert fetch_release("s3://b/bundles/bundle-x.tar.gz", sha, tmp_path) == raw
    assert seen == {"bucket": "b", "key": f"bundles/risk-{sha[:16]}.json.gz", "owner": "111122223333"}
    with pytest.raises(SystemExit, match="mismatch"):
        fetch_release("s3://b/bundles/bundle-x.tar.gz", "0" * 64, tmp_path)
