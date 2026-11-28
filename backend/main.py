"""RegiTrace API.   Run:  uvicorn main:app --reload --port 8000"""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import agents as A
import db
import graph
import llm
import json


def audit_trial(conn, trial_id):
    ctx = db.load_context(conn, trial_id)
    if ctx is None:
        raise HTTPException(404, f"Trial {trial_id} not found")
    return db.save_audit(conn, trial_id, graph.run_audit(ctx))


def audit_all(conn):
    for r in conn.execute("SELECT id FROM trials ORDER BY id").fetchall():
        audit_trial(conn, r["id"])


def audit_starter_trials(conn):
    """Seed the dashboard with the original checked examples; leave added demo rows open."""
    for trial in db.TRIALS:
        if trial.get("auto_audit", True):
            audit_trial(conn, trial["id"])


@asynccontextmanager
async def lifespan(app):
    db.init_db()
    conn = db.get_conn()
    try:
        if conn.execute("SELECT COUNT(*) FROM audits").fetchone()[0] == 0:
            audit_starter_trials(conn)  # new demo rows stay unchecked
    finally:
        conn.close()
    yield


app = FastAPI(title="RegiTrace", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


class ReviewIn(BaseModel):
    decision: Literal["valid", "false_positive", "inconclusive"]
    note: str = ""


class FlagIn(BaseModel):
    flagged: bool = True
    reason: str = ""


# ------------------------------------------------------------------ status
@app.get("/api/health")
def health():
    return {"ok": True, "engine": "langgraph" if graph.HAVE_LANGGRAPH else "sequential",
            "llm": f"ollama:{llm.MODEL}" if llm.available() else "rule-based (no local LLM running)"}


# --------------------------------------------------------------- dashboard
@app.get("/api/stats")
def stats():
    conn = db.get_conn()
    try:
        L = db.LATEST_AUDITS
        one = lambda q, *a: conn.execute(q, a).fetchone()[0]
        total = one("SELECT COUNT(*) FROM trials")
        checked = one("SELECT COUNT(DISTINCT trial_id) FROM audits")
        with_gaps = one(f"SELECT COUNT(DISTINCT trial_id) FROM findings WHERE audit_id IN {L}")
        gaps = one(f"SELECT COUNT(*) FROM findings WHERE audit_id IN {L}")
        group = lambda col: {r[0]: r[1] for r in conn.execute(
            f"SELECT {col}, COUNT(*) FROM findings WHERE audit_id IN {L} GROUP BY {col}")}
        risk = {r[0]: r[1] for r in conn.execute(f"SELECT risk, COUNT(*) FROM audits WHERE id IN {L} GROUP BY risk")}
        reviewed = gaps - group("status").get("pending", 0)
        return {"trials_total": total, "trials_checked": checked, "trials_with_gaps": with_gaps,
                "gaps_found": gaps, "reviewed": reviewed, "pending": group("status").get("pending", 0),
                "by_agent": group("agent"), "by_severity": group("severity"), "by_status": group("status"),
                "by_risk": risk,
                "in_queue": one(f"SELECT COUNT(*) FROM findings WHERE audit_id IN {L} AND status='pending' AND (flagged=1 OR needs_review=1)")}
    finally:
        conn.close()


# ------------------------------------------------------------------ trials
@app.get("/api/facets")
def facets():
    conn = db.get_conn()
    try:
        col = lambda c: [r[0] for r in conn.execute(f"SELECT DISTINCT {c} FROM trials ORDER BY {c}")]
        return {"areas": col("research_area"), "statuses": col("status"), "phases": col("phase"), "sponsors": col("sponsor")}
    finally:
        conn.close()


@app.get("/api/trials")
def list_trials(q: str = "", area: str = "", status: str = "", phase: str = "", sponsor: str = "",
                risk: str = "", publication: str = "", review: str = ""):
    conn = db.get_conn()
    try:
        rows = [dict(r) for r in conn.execute(f"""
            SELECT t.id, t.title, t.sponsor, t.condition, t.status, t.phase, t.research_area,
                   (SELECT COUNT(*) FROM publications p WHERE p.trial_id=t.id) AS has_publication,
                   a.id AS audit_id, a.score, a.risk, a.finding_count,
                   (SELECT COUNT(*) FROM findings f WHERE f.audit_id=a.id AND f.status='pending') AS pending,
                   (SELECT COUNT(*) FROM findings f WHERE f.audit_id=a.id AND f.status='pending' AND f.flagged=1) AS flagged
            FROM trials t LEFT JOIN audits a ON a.id IN {db.LATEST_AUDITS} AND a.trial_id=t.id
            ORDER BY t.id""")]
    finally:
        conn.close()
    ql = q.lower().strip()

    def keep(r):
        if ql and ql not in " ".join(str(r[k]) for k in ("id", "title", "sponsor", "condition", "research_area")).lower():
            return False
        for want, key in ((area, "research_area"), (status, "status"), (phase, "phase"), (sponsor, "sponsor"), (risk, "risk")):
            if want and r[key] != want:
                return False
        if publication == "yes" and not r["has_publication"]:
            return False
        if publication == "no" and r["has_publication"]:
            return False
        if review == "flagged" and not r["flagged"]:
            return False
        if review == "pending" and not r["pending"]:
            return False
        return True
    return [r for r in rows if keep(r)]


@app.get("/api/trials/{trial_id}")
def trial_detail(trial_id: str):
    conn = db.get_conn()
    try:
        t = db.get_trial(conn, trial_id)
        if not t:
            raise HTTPException(404, "Trial not found")
        pub = t.pop("publication")
        a = conn.execute("SELECT * FROM audits WHERE trial_id=? ORDER BY id DESC LIMIT 1", (trial_id,)).fetchone()
        audit = None
        if a:
            audit = dict(a)
            for k in ("analysis", "trace", "comparison"):
                audit[k] = json.loads(audit[k])
            audit["findings"] = [db.finding_row(r) for r in conn.execute(
                "SELECT * FROM findings WHERE audit_id=? ORDER BY "
                "CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, confidence DESC", (a["id"],))]
        history = [dict(r) for r in conn.execute(
            "SELECT id, run_at, score, risk, finding_count FROM audits WHERE trial_id=? ORDER BY id DESC", (trial_id,))]
        reviews = [dict(r) for r in conn.execute(
            "SELECT r.*, f.title FROM reviews r JOIN findings f ON f.id=r.finding_id WHERE r.trial_id=? ORDER BY r.id DESC", (trial_id,))]
        return {"trial": t, "publication": pub, "audit": audit, "history": history, "reviews": reviews}
    finally:
        conn.close()


@app.post("/api/trials/{trial_id}/audit")
def run_trial_audit(trial_id: str):
    conn = db.get_conn()
    try:
        audit_trial(conn, trial_id)
    finally:
        conn.close()
    return trial_detail(trial_id)


@app.post("/api/audit-all")
def run_all_audits():
    conn = db.get_conn()
    try:
        audit_all(conn)
    finally:
        conn.close()
    return stats()


# ---------------------------------------------------------------- findings
@app.get("/api/findings")
def list_findings(status: str = "all"):
    """status: all | queue (flagged or low confidence, not yet decided) | valid | false_positive | inconclusive | pending"""
    conn = db.get_conn()
    try:
        q = (f"SELECT f.*, t.title AS trial_title FROM findings f JOIN trials t ON t.id=f.trial_id "
             f"WHERE f.audit_id IN {db.LATEST_AUDITS}")
        args = []
        if status == "queue":
            q += " AND f.status='pending' AND (f.flagged=1 OR f.needs_review=1)"
        elif status != "all":
            q += " AND f.status=?"
            args.append(status)
        q += " ORDER BY f.flagged DESC, f.needs_review DESC, f.confidence ASC"
        return [db.finding_row(r) for r in conn.execute(q, args)]
    finally:
        conn.close()


@app.post("/api/findings/{finding_id}/flag")
def flag_finding(finding_id: int, body: FlagIn):
    """A user sends a finding to the reviewer queue (or withdraws it)."""
    conn = db.get_conn()
    try:
        if not conn.execute("SELECT 1 FROM findings WHERE id=?", (finding_id,)).fetchone():
            raise HTTPException(404, "Finding not found")
        conn.execute("UPDATE findings SET flagged=?, flag_reason=?, flagged_at=? WHERE id=?",
                     (int(body.flagged), body.reason.strip() if body.flagged else "", db.now() if body.flagged else None, finding_id))
        conn.commit()
        return db.finding_row(conn.execute("SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone())
    finally:
        conn.close()


@app.post("/api/findings/{finding_id}/review")
def review_finding(finding_id: int, body: ReviewIn):
    conn = db.get_conn()
    try:
        f = conn.execute("SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
        if not f:
            raise HTTPException(404, "Finding not found")
        conn.execute("UPDATE findings SET status=?, remembered=0 WHERE id=?", (body.decision, finding_id))
        conn.execute("INSERT INTO reviews (finding_id,trial_id,agent,type,decision,note,reviewed_at) VALUES (?,?,?,?,?,?,?)",
                     (finding_id, f["trial_id"], f["agent"], f["type"], body.decision, body.note.strip(), db.now()))
        conn.commit()
        return db.finding_row(conn.execute("SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone())
    finally:
        conn.close()


# ------------------------------------------------------------------ memory
@app.get("/api/memory")
def memory():
    conn = db.get_conn()
    try:
        rules = []
        for m in db.get_memory(conn).values():
            factor = A.memory_factor(m)
            rules.append({**m, "factor": factor,
                          "effect": "confidence raised" if factor > 1 else "confidence lowered" if factor < 1 else "no change"})
        rules.sort(key=lambda r: r["factor"])
        history = [dict(r) for r in conn.execute(
            "SELECT r.*, t.title AS trial_title FROM reviews r JOIN trials t ON t.id=r.trial_id ORDER BY r.id DESC")]
        return {"rules": rules, "history": history}
    finally:
        conn.close()


@app.post("/api/reset")
def reset():
    db.init_db(reset=True)
    conn = db.get_conn()
    try:
        audit_starter_trials(conn)
    finally:
        conn.close()
    return {"ok": True}


# Serve the built React app (after `npm run build`) from the same server, if present.
DIST = Path(__file__).parent.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
