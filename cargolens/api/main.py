"""CargoLens API.

    uvicorn cargolens.api.main:app --reload            (dev; the React app proxies /api to it)

Endpoints (all under /api, all require sign-in except /auth/login and /health):
    POST /auth/login, POST /auth/logout, GET /auth/me
    GET  /queue                       risk-ranked arrivals with filters
    GET  /shipments/{id}              full evidence: declaration, flags, scan summary, risk factors, history
    GET  /shipments/{id}/layers/{l}   scan | goods | heat  (PNG)
    POST /shipments/{id}/decision     clear | inspect  (inspect returns a simulated outcome in simulation mode)
    GET  /stats                       supervisor dashboard figures
    GET  /meta                        categories, colours, flag catalogue, model card summary
    GET  /audit, GET /audit/verify    auditor views of the hash-chained decision log
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..catalog import CATEGORIES
from . import audit, metrics
from .config import get_settings
from .db import AuditEntry, GroundTruth, ModelScore, RevokedToken, Shipment, User, create_all, get_db, session
from .ratelimit import limiter
from .risk_release import BASELINE, not_servable
from .security import COOKIE, csrf, current_user, make_token, require, verify_or_dummy

@asynccontextmanager
async def lifespan(_app: FastAPI):
    create_all()
    s = get_settings()
    db = session()
    try:
        why = not_servable(db, s.risk_model)
    finally:
        db.close()
    if why:     # the pod never becomes ready, so the canary stops here instead of showing officers these scores
        raise RuntimeError(f"Risk model {s.risk_model} {why}. Refusing to start.")
    metrics.start(s.metrics_port, _model())
    yield


_PROD = get_settings().production
# Interactive API docs are a development aid; production hides them (less attack surface).
app = FastAPI(title="CargoLens API", version="0.4.0", lifespan=lifespan,
              docs_url=None if _PROD else "/api/docs", redoc_url=None,
              openapi_url=None if _PROD else "/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=1024)

ALL_ROLES = ("officer", "supervisor", "auditor")
DECIDERS = ("officer", "supervisor")
LAYERS = {"scan", "goods", "heat"}
SID = re.compile(r"^[A-Z]{2}-[0-9A-Z]{1,12}$")

# Content Security Policy: only this origin may supply scripts, styles, fonts, images and API calls.
# 'unsafe-inline' for styles is needed for React style attributes (no inline SCRIPT is allowed).
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def measure(request, call_next):
    start, status = time.perf_counter(), 500
    try:
        resp = await call_next(request)
        status = resp.status_code
        return resp
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        metrics.observe(route, request.method, status, time.perf_counter() - start)


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Content-Security-Policy", CSP)
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if _PROD:
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    h.setdefault("Cache-Control", "no-store" if request.url.path.startswith("/api/") and "/layers/" not in request.url.path else "private, max-age=3600")
    return resp


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------------------- auth
class LoginBody(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.post("/api/auth/login", dependencies=[Depends(csrf)])
def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    username = body.username.strip().lower()
    ip = client_ip(request)
    keys = (f"ip:{ip}", f"user:{username}")
    wait = limiter.retry_after(*keys)
    if wait:
        raise HTTPException(429, f"Too many failed sign-in attempts. Try again in {wait // 60 + 1} min.",
                            headers={"Retry-After": str(wait)})
    user = db.get(User, username)
    if not verify_or_dummy(body.password, user.password_hash if user else None):
        limiter.fail(*keys)
        # Failed sign-ins are audited (username as typed, truncated) so brute-force attempts are visible.
        audit.append(db, username[:64] or "(blank)", "-", "(auth)", "login_failed", "", {"ip": ip})
        db.commit()
        raise HTTPException(401, "Incorrect username or password")
    limiter.reset(f"user:{username}")
    audit.append(db, user.username, user.role, "(auth)", "login", "", {"ip": ip})
    db.commit()
    s = get_settings()
    response.set_cookie(COOKIE, make_token(user.username, user.role, user.display_name), httponly=True,
                        secure=s.cookie_secure, samesite="strict", max_age=s.token_minutes * 60, path="/")
    return {"username": user.username, "name": user.display_name, "role": user.role}


@app.post("/api/auth/logout", dependencies=[Depends(csrf)])
def logout(response: Response, user: dict = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    db.merge(RevokedToken(jti=user["jti"], expires_at=datetime.fromtimestamp(user["exp"], timezone.utc)))
    audit.append(db, user["username"], user["role"], "(auth)", "logout")
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: dict = Depends(current_user)) -> dict:
    return {k: user[k] for k in ("username", "role", "name")}


# ---------------------------------------------------------------------------- risk model in use
def _model() -> str:
    return get_settings().risk_model or BASELINE


def _score_source(db: Session):
    """The table this pod reads scores from. An incomplete release is an error: an inner join would silently drop
    shipments from the queue, and officers would never know they were missing."""
    version = get_settings().risk_model
    if not version:
        return Shipment
    why = not_servable(db, version)
    if why:
        raise HTTPException(503, f"Risk model {version} {why}")
    return ModelScore


def _scored():
    """Shipments with the score of the model this pod serves: (shipment, score) pairs."""
    version = get_settings().risk_model
    if not version:
        return select(Shipment, Shipment)
    return select(Shipment, ModelScore).join(
        ModelScore, (ModelScore.shipment_id == Shipment.id) & (ModelScore.version == version))


# ---------------------------------------------------------------------------- queue
def _row(s: Shipment, sc: Shipment | ModelScore) -> dict:
    a, rec = s.analysis, s.record
    w = a["weight"]["evidence"]
    return {
        "id": s.id, "arrival_date": s.arrival_date, "container_id": s.container_id, "origin": s.origin,
        "regime": s.regime, "declared": s.declared_summary, "risk_score": sc.risk_score, "band": sc.band,
        "status": s.status, "flags": s.top_flags,
        "n_flags": sum(1 for f in a["flags"] if f["severity"] != "info"),
        "weight_diff_pct": w["difference_pct"], "declared_kg": w["declared_kg"],
        "shipper": rec["shipper"]["name"], "consignee": rec["consignee"]["name"],
        "declared_value_usd": rec["declaration"]["total_customs_value_usd"],
    }


@app.get("/api/queue")
def queue(band: str | None = None, status: str | None = None, q: str | None = None,
          regime: str | None = None, sort: Literal["risk", "arrival"] = "risk",
          limit: int = Query(1000, ge=1, le=2000), offset: int = Query(0, ge=0),
          user: dict = Depends(require(*ALL_ROLES)), db: Session = Depends(get_db)) -> dict:
    src = _score_source(db)
    stmt = _scored()
    if band:
        stmt = stmt.where(src.band.in_(band.split(",")))
    if status:
        stmt = stmt.where(Shipment.status.in_(status.split(",")))
    if regime:
        stmt = stmt.where(Shipment.regime == regime)
    if q:
        like = f"%{q.strip()[:64]}%"
        stmt = stmt.where(or_(Shipment.id.ilike(like), Shipment.container_id.ilike(like),
                              Shipment.declared_summary.ilike(like), Shipment.origin.ilike(like)))
    total = db.scalar(stmt.with_only_columns(func.count(Shipment.id)))
    # Order by the underlying probability: many shipments share a rounded score of 100.
    order = (src.risk_probability.desc(), Shipment.id) if sort == "risk" else (Shipment.arrival_date.desc(), Shipment.id)
    rows = db.execute(stmt.order_by(*order).offset(offset).limit(limit)).all()
    return {"total": total, "risk_model": _model(), "items": [_row(s, sc) for s, sc in rows]}


# ---------------------------------------------------------------------------- shipment detail
def _get(db: Session, sid: str, lock: bool = False) -> Shipment:
    if not SID.match(sid):
        raise HTTPException(404, "Shipment not found")
    # lock=True takes a row lock (Postgres) so two officers cannot both decide the same shipment.
    s = db.get(Shipment, sid, with_for_update=lock)
    if not s:
        raise HTTPException(404, "Shipment not found")
    return s


def _history(db: Session, sid: str) -> list[dict]:
    rows = db.scalars(select(AuditEntry).where(AuditEntry.shipment_id == sid).order_by(AuditEntry.id)).all()
    return [{"id": e.id, "at": e.ts, "user": e.username, "role": e.role, "action": e.action, "note": e.note,
             "payload": e.payload, "hash": e.hash[:12]} for e in rows]


@app.get("/api/shipments/{sid}")
def shipment(sid: str, user: dict = Depends(require(*ALL_ROLES)), db: Session = Depends(get_db)) -> dict:
    s = _get(db, sid)
    src = _score_source(db)
    sc = s if src is Shipment else db.get(ModelScore, (get_settings().risk_model, sid))
    # Viewing evidence is itself logged: who looked at what, and when, is part of accountability.
    audit.append(db, user["username"], user["role"], sid, "viewed", "", {"risk_model": _model()})
    db.commit()
    better = select(func.count()).select_from(src).where(src.risk_probability > sc.risk_probability)
    if src is ModelScore:
        better = better.where(ModelScore.version == get_settings().risk_model)
    rank = db.scalar(better) + 1
    total = db.scalar(select(func.count()).select_from(Shipment))
    return {**_row(s, sc), "record": s.record, "analysis": s.analysis, "risk": sc.risk, "risk_model": _model(),
            "rank": rank, "of": total, "history": _history(db, sid),
            "simulation": get_settings().simulation}


@app.get("/api/shipments/{sid}/layers/{layer}")
def layer(sid: str, layer: str, user: dict = Depends(require(*ALL_ROLES))):
    if layer not in LAYERS or not SID.match(sid):
        raise HTTPException(404, "Unknown layer")
    path = get_settings().app_dir / "scans" / sid / f"{layer}.png"
    if not path.exists():
        raise HTTPException(404, "Layer not rendered")
    return FileResponse(path, media_type="image/png")


class DecisionBody(BaseModel):
    action: Literal["clear", "inspect"]
    note: str = Field(default="", max_length=2000)
    # The model whose score the officer saw. During a canary another pod, serving another model, may handle the
    # decision, so the page says which one it showed and the audit entry records exactly that.
    risk_model: str | None = Field(default=None, max_length=32)


def _seen_score(db: Session, s: Shipment, seen: str) -> Shipment | ModelScore:
    if seen == BASELINE:
        return s
    sc = None if not_servable(db, seen) else db.get(ModelScore, (seen, s.id))
    if sc is None:
        raise HTTPException(409, "The risk model has changed. Reload the page and check the score again.")
    return sc


def _simulated_outcome(gt: dict) -> dict:
    """What a physical inspection would find. Uses synthetic ground truth and is clearly labelled as such."""
    return {
        "simulated": True,
        "finding": bool(gt["is_irregular"]),
        "irregularity_type": gt["irregularity_type"],
        "explanation": gt["explanation"],
        "revenue_at_risk_usd": gt.get("revenue_at_risk_usd", 0.0),
        "prohibited_goods": gt.get("prohibited_goods", False),
        "concealment_bbox": gt.get("concealment_bbox"),
    }


@app.post("/api/shipments/{sid}/decision", dependencies=[Depends(csrf)])
def decide(sid: str, body: DecisionBody, user: dict = Depends(require(*DECIDERS)), db: Session = Depends(get_db)) -> dict:
    s = _get(db, sid, lock=True)
    if s.status != "pending":
        raise HTTPException(409, f"Already decided ({s.status})")
    seen = body.risk_model or _model()
    sc = _seen_score(db, s, seen)
    payload: dict = {"risk_score": sc.risk_score, "band": sc.band, "risk_model": seen}
    outcome = None
    if body.action == "clear":
        s.status = "cleared"
    else:
        if get_settings().simulation:
            gt = db.get(GroundTruth, sid)
            outcome = _simulated_outcome(gt.data) if gt else None
        s.status = "finding" if outcome and outcome["finding"] else ("inspected_clear" if outcome else "inspect")
        payload["outcome"] = outcome
    audit.append(db, user["username"], user["role"], sid, body.action, body.note, payload)
    db.commit()
    metrics.DECISIONS.labels(seen, body.action).inc()
    return {"status": s.status, "outcome": outcome, "history": _history(db, sid)}


# ---------------------------------------------------------------------------- dashboard
@app.get("/api/stats")
def stats(user: dict = Depends(require("supervisor", "auditor")), db: Session = Depends(get_db)) -> dict:
    _score_source(db)
    pairs = db.execute(_scored()).all()
    rows = [s for s, _ in pairs]
    n = len(rows)
    bands = Counter(sc.band for _, sc in pairs)
    high = Counter(s.origin for s, sc in pairs if sc.band == "high")
    statuses = Counter(s.status for s in rows)
    flags = Counter(f["code"] for s in rows for f in s.analysis["flags"] if f["severity"] != "info")
    hist = Counter(min(9, sc.risk_score // 10) for _, sc in pairs)
    inspected = [s for s in rows if s.status in ("finding", "inspected_clear")]
    findings = [s for s in inspected if s.status == "finding"]
    out = {
        "total": n, "risk_model": _model(), "bands": dict(bands), "statuses": dict(statuses),
        "flags": dict(flags.most_common()),
        "risk_histogram": [{"bucket": f"{b * 10}-{b * 10 + 9}", "count": hist.get(b, 0)} for b in range(10)],
        "inspected": len(inspected), "findings": len(findings),
        "hit_rate": len(findings) / len(inspected) if inspected else None,
        "by_origin": [{"origin": o, "count": c, "high": high[o]}
                      for o, c in Counter(s.origin for s in rows).most_common()],
    }
    if get_settings().simulation:
        # Simulation-only evaluation: what the ranking WOULD achieve if officers followed it.
        gts = {g.shipment_id: g.data for g in db.scalars(select(GroundTruth))}
        ranked = [s for s, _ in sorted(pairs, key=lambda p: -p[1].risk_probability)]
        irregular = sum(1 for s in rows if gts.get(s.id, {}).get("is_irregular"))
        curve = []
        for pct in (1, 2, 5, 10, 15, 20, 30, 50):
            k = max(1, round(n * pct / 100))
            top = ranked[:k]
            caught = sum(1 for s in top if gts.get(s.id, {}).get("is_irregular"))
            revenue = sum(gts.get(s.id, {}).get("revenue_at_risk_usd", 0) for s in top)
            curve.append({"budget_pct": pct, "inspections": k, "detected": caught,
                          "detection_rate": caught / irregular if irregular else 0, "hit_rate": caught / k,
                          "revenue_usd": round(revenue)})
        total_revenue = sum(g.get("revenue_at_risk_usd", 0) for g in gts.values())
        recovered = sum(gts[s.id].get("revenue_at_risk_usd", 0) for s in findings if s.id in gts)
        out["simulation"] = {"irregular_total": irregular, "targeting_curve": curve,
                             "revenue_at_risk_total_usd": round(total_revenue),
                             "revenue_recovered_by_findings_usd": round(recovered)}
    return out


# ---------------------------------------------------------------------------- meta / audit
FLAG_GUIDE = {
    "GOODS_MISMATCH": "Scan shows different goods from those declared",
    "UNDECLARED_GOODS": "Goods in the scan that are not on the declaration",
    "DECLARED_GOODS_NOT_SEEN": "Declared goods missing from the scan",
    "WEIGHT_EXCESS": "Physics weight estimate well above declared weight",
    "WEIGHT_DEFICIT": "Physics weight estimate well below declared weight",
    "CONCEALMENT_SUSPECTED": "Region that looks like hidden items or a built compartment",
    "COMMERCIAL_QUANTITY": "Block of identical commercial packages inside personal effects",
    "REPEAT_RELIEF_PATTERN": "Electronics again in personal effects from a frequent claimant",
    "FREQUENT_RELIEF_CLAIMS": "Personal-effects relief claimed repeatedly",
    "HS_DESCRIPTION_MISMATCH": "Description names goods of a different HS code",
    "MISCLASSIFICATION_TARGET": "Declared code is a frequent target of misclassification",
    "VALUE_LOW": "Declared value per kg below the typical range",
    "UNUSUAL_FOR_SHIPPER": "Goods outside the shipper's usual trade",
    "HS_UNKNOWN": "HS code not in the reference tariff",
}


@app.get("/api/meta")
def meta(user: dict = Depends(require(*ALL_ROLES))) -> dict:
    card_path = get_settings().app_dir / "model_card.json"          # written by the loader from the bundle
    model_card = json.loads(card_path.read_text()) if card_path.exists() else None
    return {
        "categories": {k: {"label": c.label, "color": c.color} for k, c in CATEGORIES.items()},
        "flags": FLAG_GUIDE,
        "scan": {"width": 512, "height": 128, "layer_scale": 2, "interior": [14, 112, 16, 496],
                 "px_per_m": round(480 / 12.03, 3)},
        "model_card": model_card,
        "risk_model": _model(),
        "simulation": get_settings().simulation,
        "user": {k: user[k] for k in ("username", "role", "name")},
    }


# What the audit page may show of an entry's hashed payload. An allow-list: sign-in entries hold IP addresses, and
# decision entries hold the simulated outcome.
AUDIT_DETAIL = ("risk_model", "risk_score", "band", "sha256", "simulated", "n", "checks", "auc", "baseline_auc",
                "detection_at_20pct", "baseline_detection_at_20pct", "top25_overlap", "high_share")


@app.get("/api/audit")
def audit_log(limit: int = Query(200, ge=1, le=1000), models: bool = False,
              user: dict = Depends(require("auditor", "supervisor")), db: Session = Depends(get_db)) -> list[dict]:
    """Newest entries first. `models`: only the gate's verdicts, which officer activity soon pushes off the page."""
    q = select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)
    if models:
        q = q.where(AuditEntry.shipment_id == "(model)")
    return [{"id": e.id, "at": e.ts, "user": e.username, "role": e.role, "shipment_id": e.shipment_id,
             "action": e.action, "note": e.note, "detail": {k: e.payload[k] for k in AUDIT_DETAIL if k in e.payload},
             "hash": e.hash, "prev_hash": e.prev_hash} for e in db.scalars(q)]


@app.get("/api/audit/verify")
def audit_verify(user: dict = Depends(require("auditor", "supervisor")), db: Session = Depends(get_db)) -> dict:
    return audit.verify_chain(db)


# ---------------------------------------------------------------------------- built frontend (production)
_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
if _DIST.exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/") or path == "api":
            raise HTTPException(404, "Not found")       # unknown API paths fail explicitly, never fall through to the app
        if path == "favicon.svg":
            return FileResponse(_DIST / "favicon.svg", media_type="image/svg+xml")
        return FileResponse(_DIST / "index.html")
