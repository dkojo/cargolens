"""Serving side of the deployment: load an exported bundle into the app database. No PyTorch needed.

    python -m cargolens.api.loader data/bundle --reset [--credentials-out FILE]
    python -m cargolens.api.loader s3://bucket/bundles/bundle-x.tar.gz --sha256 <hex> --if-empty
    python -m cargolens.api.loader s3://bucket/bundles/bundle-x.tar.gz --sha256 <hex> --files-only

Verifies the bundle checksum, copies the scan layers into CARGOLENS_APP_DIR, upserts shipments and
ground truth, and creates the demo accounts with RANDOM passwords. Passwords are printed to a file
only (default <app_dir>/demo-credentials.txt). On AWS, the bootstrap script moves that file into
SSM Parameter Store (encrypted) and deletes it from disk.

On Kubernetes (docs/deployment.md, Phase 6) the bundle is a .tar.gz archive in private S3, pinned by
its SHA-256: a one-off Job loads the database (--if-empty, so redeploys keep officers' decisions) and
each API pod's init container fetches only the scan images (--files-only). The demo passwords then come
from CARGOLENS_DEMO_PASSWORDS (JSON, synced from AWS Secrets Manager) and are never written to disk.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import tarfile
import tempfile
from pathlib import Path

from sqlalchemy import delete, func, select, text

from . import db as dbm
from .config import get_settings
from .security import hash_password

DEMO_USERS = [
    ("officer", "Duty Officer 1", "officer"),
    ("officer2", "Duty Officer 2", "officer"),
    ("supervisor", "Shift Supervisor", "supervisor"),
    ("auditor", "Compliance Auditor", "auditor"),
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _local_path(source: str) -> Path:
    """Match a local bundle argument against the bundles that exist: /bundle (the container mount), and
    CARGOLENS_BUNDLE_ROOT (default data/) and its direct children. The argument only selects an entry from
    this list; it is never used as a path itself, so it cannot make the loader read elsewhere."""
    wanted = os.path.realpath(source)
    root = Path(os.environ.get("CARGOLENS_BUNDLE_ROOT") or "data")
    known = [Path("/bundle"), root, *(root.iterdir() if root.is_dir() else [])]
    for candidate in known:
        if os.path.realpath(candidate) == wanted:
            return candidate
    raise SystemExit("Not a known bundle (outside /bundle and CARGOLENS_BUNDLE_ROOT). Refusing to read it.")


def fetch(source: str, expected_sha256: str | None, workdir: Path) -> Path:
    """Return a local bundle directory. A directory is used as is; a .tar.gz (local path or s3:// URI)
    must match expected_sha256 before anything in it is read."""
    local = None if source.startswith("s3://") else _local_path(source)
    if local is not None and local.is_dir():
        return local
    if not expected_sha256:
        raise SystemExit("A bundle archive needs --sha256: refusing to load an unpinned archive.")
    archive = workdir / "bundle.tar.gz"
    if local is None:
        import boto3  # only needed for remote bundles; credentials come from EKS Pod Identity
        bucket, _, key = source[len("s3://"):].partition("/")
        # The bucket must belong to the expected AWS account (CARGOLENS_BUNDLE_BUCKET_OWNER, from Secrets
        # Manager; otherwise our own account): a look-alike bucket in another account is refused by S3 itself.
        owner = os.environ.get("CARGOLENS_BUNDLE_BUCKET_OWNER") or boto3.client("sts").get_caller_identity()["Account"]
        boto3.client("s3").download_file(bucket, key, str(archive), ExtraArgs={"ExpectedBucketOwner": owner})
    else:
        shutil.copy(local, archive)
    actual = _sha256_file(archive)
    if actual != expected_sha256.lower():
        raise SystemExit(f"Bundle archive checksum mismatch (got {actual[:16]}...). Refusing to load.")
    out = workdir / "bundle"
    with tarfile.open(archive, "r:gz") as tf:
        tf.extractall(out, filter="data")  # rejects absolute paths, '..', links outside, device files
    archive.unlink()
    # infra/publish-bundle.sh packs the bundle under bundle/; no other directory name from the archive is used
    return out if (out / "manifest.json").exists() else out / "bundle"


def _demo_passwords() -> dict[str, str]:
    raw = os.environ.get("CARGOLENS_DEMO_PASSWORDS")
    return json.loads(raw) if raw else {}


def copy_files(bundle: Path) -> None:
    settings = get_settings()
    scans_dst = settings.app_dir / "scans"
    if (bundle / "scans").resolve() != scans_dst.resolve():
        shutil.copytree(bundle / "scans", scans_dst, dirs_exist_ok=True)
    if (bundle / "model_card.json").exists():
        shutil.copy(bundle / "model_card.json", settings.app_dir / "model_card.json")


def load(bundle: Path, reset: bool = False, credentials_out: Path | None = None,
         if_empty: bool = False, files_only: bool = False) -> dict:
    settings = get_settings()
    manifest = json.loads((bundle / "manifest.json").read_text())
    digest = hashlib.sha256((bundle / "rows.jsonl").read_bytes()).hexdigest()
    if digest != manifest["rows_sha256"]:
        raise SystemExit("Bundle checksum mismatch: rows.jsonl was altered or truncated. Refusing to load.")

    copy_files(bundle)
    if files_only:
        print(f"Copied scan images from {bundle} into {settings.app_dir}")
        return {"shipments": 0, "new_users": 0}

    dbm.create_all()
    db = dbm.session()
    if if_empty and not reset and db.scalar(select(func.count()).select_from(dbm.Shipment)):
        db.close()
        print("Database already loaded: keeping existing shipments, decisions and audit trail.")
        return {"shipments": 0, "new_users": 0}
    if reset:
        for table in (dbm.AuditEntry, dbm.RevokedToken, dbm.GroundTruth, dbm.Shipment, dbm.User):
            db.execute(delete(table))
        if db.get_bind().dialect.name == "postgresql":
            # A fresh audit trail should start at entry #1, not continue the old numbering.
            db.execute(text("ALTER SEQUENCE IF EXISTS audit_log_id_seq RESTART WITH 1"))
        db.commit()

    given = _demo_passwords()
    creds = []
    for username, name, role in DEMO_USERS:
        if db.get(dbm.User, username) is None:
            pw = given.get(username) or secrets.token_urlsafe(12)
            db.add(dbm.User(username=username, display_name=name, role=role, password_hash=hash_password(pw)))
            if username not in given:
                creds.append(f"{username:12s} {pw:20s} ({role})")
    db.commit()

    n = 0
    for line in (bundle / "rows.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        db.merge(dbm.Shipment(status="pending", **r))
        n += 1
    for line in (bundle / "ground_truth.jsonl").read_text(encoding="utf-8").splitlines():
        g = json.loads(line)
        db.merge(dbm.GroundTruth(shipment_id=g["id"], data=g["data"]))
    db.commit()
    db.close()

    if creds:
        path = credentials_out or settings.app_dir / "demo-credentials.txt"
        path.write_text("CargoLens demo accounts (keep private)\n\n" + "\n".join(creds) + "\n")
        print(f"Demo credentials written to {path}")
    print(f"Loaded {n} shipments from {bundle} (sha256 {digest[:16]}...)")
    return {"shipments": n, "new_users": len(creds)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle", help="bundle directory, .tar.gz archive, or s3://bucket/key.tar.gz")
    ap.add_argument("--sha256", default=None, help="expected SHA-256 of a bundle archive (required for archives)")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--if-empty", action="store_true", help="skip the database load if shipments already exist")
    ap.add_argument("--files-only", action="store_true", help="copy scan images only; don't touch the database")
    ap.add_argument("--credentials-out", type=Path, default=None)
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        bundle = fetch(a.bundle, a.sha256, Path(tmp))
        load(bundle, a.reset, a.credentials_out, a.if_empty, a.files_only)


if __name__ == "__main__":
    main()
