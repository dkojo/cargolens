"""Bundle loader: archive pinning, safe extraction, files-only mode, idempotent reloads, given passwords."""

import hashlib
import io
import json
import tarfile

import pytest

ROW = {"id": "CL-L0", "arrival_date": "2026-11-20", "container_id": "CLXU0000000", "origin": "Valdoria",
       "regime": "commercial_import", "declared_summary": "Smartphones (10 cartons)", "risk_score": 91,
       "risk_probability": 0.91, "band": "high", "top_flags": [], "record": {}, "analysis": {}, "risk": {}}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CARGOLENS_APP_DIR", str(tmp_path / "app"))
    monkeypatch.setenv("CARGOLENS_BUNDLE_ROOT", str(tmp_path))
    monkeypatch.delenv("CARGOLENS_DEMO_PASSWORDS", raising=False)
    from cargolens.api import config, db as dbm
    config.get_settings.cache_clear()
    dbm._engine = None
    dbm._Session = None
    yield tmp_path
    config.get_settings.cache_clear()
    dbm._engine = None
    dbm._Session = None


def make_bundle(root):
    b = root / "bundle"
    (b / "scans" / "CL-L0").mkdir(parents=True)
    (b / "scans" / "CL-L0" / "xray.png").write_bytes(b"png")
    rows = json.dumps(ROW) + "\n"
    (b / "rows.jsonl").write_bytes(rows.encode())
    (b / "ground_truth.jsonl").write_text(json.dumps({"id": "CL-L0", "data": {"is_irregular": True}}) + "\n")
    (b / "manifest.json").write_text(json.dumps({"rows_sha256": hashlib.sha256(rows.encode()).hexdigest()}))
    return b


def make_archive(root, bundle):
    path = root / "bundle.tar.gz"
    with tarfile.open(path, "w:gz") as tf:
        tf.add(bundle, arcname="bundle")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def count_shipments():
    from cargolens.api import db as dbm
    s = dbm.session()
    try:
        return s.query(dbm.Shipment).count()
    finally:
        s.close()


def test_local_paths_outside_the_bundle_roots_are_refused(env, monkeypatch):
    from cargolens.api import loader
    bundle = make_bundle(env)
    (env / "root").mkdir()
    monkeypatch.setenv("CARGOLENS_BUNDLE_ROOT", str(env / "root"))
    for source in (bundle, env / "root" / ".." / "bundle"):
        with pytest.raises(SystemExit, match="outside"):
            loader.main([str(source)])


def test_archive_must_be_pinned(env):
    from cargolens.api import loader
    path, _ = make_archive(env, make_bundle(env))
    with pytest.raises(SystemExit, match="--sha256"):
        loader.main([str(path)])


def test_archive_with_wrong_checksum_is_refused(env):
    from cargolens.api import loader
    path, _ = make_archive(env, make_bundle(env))
    with pytest.raises(SystemExit, match="checksum mismatch"):
        loader.main([str(path), "--sha256", "0" * 64])


def test_archive_with_path_traversal_is_refused(env):
    from cargolens.api import loader
    path = env / "evil.tar.gz"
    with tarfile.open(path, "w:gz") as tf:
        info = tarfile.TarInfo("../escaped.txt")
        info.size = 4
        tf.addfile(info, io.BytesIO(b"evil"))
    with pytest.raises(tarfile.FilterError):
        loader.main([str(path), "--sha256", hashlib.sha256(path.read_bytes()).hexdigest()])
    assert not (env / "escaped.txt").exists()


def test_files_only_copies_scans_without_touching_the_database(env):
    from cargolens.api import loader
    path, sha = make_archive(env, make_bundle(env))
    loader.main([str(path), "--sha256", sha, "--files-only"])
    assert (env / "app" / "scans" / "CL-L0" / "xray.png").read_bytes() == b"png"
    assert not (env / "app" / "cargolens.db").exists()


def test_if_empty_keeps_existing_decisions(env):
    from cargolens.api import db as dbm, loader
    path, sha = make_archive(env, make_bundle(env))
    loader.main([str(path), "--sha256", sha, "--if-empty"])
    s = dbm.session()
    s.get(dbm.Shipment, "CL-L0").status = "cleared"     # an officer decided
    s.commit()
    s.close()
    loader.main([str(path), "--sha256", sha, "--if-empty"])   # a redeploy runs the load Job again
    s = dbm.session()
    assert s.get(dbm.Shipment, "CL-L0").status == "cleared"
    s.close()
    assert count_shipments() == 1


def test_demo_passwords_from_environment_are_used_and_not_written(env, monkeypatch):
    from cargolens.api import db as dbm, loader
    from cargolens.api.security import verify_password
    pws = {"officer": "o-pass-123456", "officer2": "o2-pass-123456", "supervisor": "s-pass-123456",
           "auditor": "a-pass-123456"}
    monkeypatch.setenv("CARGOLENS_DEMO_PASSWORDS", json.dumps(pws))
    loader.main([str(make_bundle(env))])
    s = dbm.session()
    assert verify_password("o-pass-123456", s.get(dbm.User, "officer").password_hash)
    s.close()
    assert not (env / "app" / "demo-credentials.txt").exists()
