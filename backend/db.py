"""SQLite layer: schema, seeding, context loading, saving audits, memory."""
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from seed_data import TRIALS

DB_PATH = Path(os.environ.get("REGITRACE_DB", Path(__file__).parent / "regitrace.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS trials (
  id TEXT PRIMARY KEY, title TEXT, sponsor TEXT, condition TEXT, phase TEXT, status TEXT,
  start_date TEXT, planned_completion TEXT, actual_completion TEXT, why_stopped TEXT,
  results_posted INTEGER, enrollment INTEGER,
  registered_primary TEXT, registered_secondary TEXT, registry_adverse_events TEXT, amendments TEXT, research_area TEXT
);
CREATE TABLE IF NOT EXISTS publications (
  id INTEGER PRIMARY KEY AUTOINCREMENT, trial_id TEXT UNIQUE, pmid TEXT, title TEXT, journal TEXT,
  year INTEGER, abstract TEXT, reported_outcomes TEXT, reported_adverse_events TEXT
);
CREATE TABLE IF NOT EXISTS audits (
  id INTEGER PRIMARY KEY AUTOINCREMENT, trial_id TEXT, run_at TEXT, engine TEXT, score INTEGER,
  risk TEXT, finding_count INTEGER, analysis TEXT, trace TEXT, comparison TEXT
);
CREATE TABLE IF NOT EXISTS findings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, audit_id INTEGER, trial_id TEXT, agent TEXT, type TEXT,
  severity TEXT, title TEXT, description TEXT, raw_confidence REAL, confidence REAL,
  needs_review INTEGER, evidence TEXT, status TEXT DEFAULT 'pending', remembered INTEGER DEFAULT 0,
  flagged INTEGER DEFAULT 0, flag_reason TEXT DEFAULT '', flagged_at TEXT
);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT, finding_id INTEGER, trial_id TEXT, agent TEXT, type TEXT,
  decision TEXT, note TEXT, reviewed_at TEXT
);
"""

TRIAL_JSON = ("registered_primary", "registered_secondary", "registry_adverse_events", "amendments")
PUB_JSON = ("reported_outcomes", "reported_adverse_events")
AREA = {"Type 2 diabetes": "Endocrinology", "Hypertension": "Cardiology", "Heart failure": "Cardiology",
        "Depression": "Psychiatry", "Asthma": "Respiratory", "COPD": "Respiratory",
        "Osteoarthritis": "Rheumatology", "Migraine": "Neurology", "Obesity": "Endocrinology",
        "Anxiety": "Mental health", "Insomnia": "Mental health", "Psoriasis": "Dermatology",
        "Stroke": "Neurology", "Rheumatoid arthritis": "Rheumatology",
        "Chronic kidney disease": "Nephrology", "Alzheimer disease": "Neurology",
        "Urinary tract infection": "Infectious disease", "Type 1 diabetes": "Endocrinology",
        "Seasonal affective disorder": "Mental health", "Postoperative nausea": "Surgery",
        "Fall prevention": "Healthy aging", "Cancer supportive care": "Oncology"}

# A "latest audit per trial" sub-query used by several endpoints.
LATEST_AUDITS = "(SELECT MAX(id) FROM audits GROUP BY trial_id)"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def now():
    return datetime.now().isoformat(timespec="seconds")


def init_db(reset=False):
    conn = get_conn()
    if not reset:  # old demo database from an earlier version: rebuild it (demo data only)
        c1 = [r[1] for r in conn.execute("PRAGMA table_info(trials)")]
        c2 = [r[1] for r in conn.execute("PRAGMA table_info(findings)")]
        reset = bool(c1) and ("research_area" not in c1 or ("flagged" not in c2))
    if reset:
        for t in ("reviews", "findings", "audits", "publications", "trials"):
            conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.executescript(SCHEMA)
    # Add missing demo rows on every startup. Existing reviews and audits stay intact.
    # New teaching records are inserted without audits, so they appear as unchecked.
    for t in TRIALS:
        conn.execute(
            "INSERT OR IGNORE INTO trials VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (t["id"], t["title"], t["sponsor"], t["condition"], t["phase"], t["status"],
             t["start_date"], t["planned_completion"], t["actual_completion"], t["why_stopped"],
             t["results_posted"], t["enrollment"], json.dumps(t["registered_primary"]),
             json.dumps(t["registered_secondary"]), json.dumps(t["registry_adverse_events"]),
             json.dumps(t["amendments"]), AREA.get(t["condition"], "Other")))
        p = t.get("publication")
        if p:
            conn.execute(
                "INSERT OR IGNORE INTO publications (trial_id,pmid,title,journal,year,abstract,reported_outcomes,"
                "reported_adverse_events) VALUES (?,?,?,?,?,?,?,?)",
                (t["id"], p["pmid"], p["title"], p["journal"], p["year"], p["abstract"],
                 json.dumps(p["reported_outcomes"]), json.dumps(p["reported_adverse_events"])))
    conn.commit()
    conn.close()


# ---------- reading trials ----------
def get_trial(conn, trial_id):
    row = conn.execute("SELECT * FROM trials WHERE id=?", (trial_id,)).fetchone()
    if not row:
        return None
    t = dict(row)
    for k in TRIAL_JSON:
        t[k] = json.loads(t[k] or "[]")
    t["results_posted"] = bool(t["results_posted"])
    p = conn.execute("SELECT * FROM publications WHERE trial_id=?", (trial_id,)).fetchone()
    if p:
        p = dict(p)
        for k in PUB_JSON:
            p[k] = json.loads(p[k] or "[]")
    t["publication"] = p
    return t


def load_context(conn, trial_id):
    """Filter-first retrieval: plain SQL selects only the trial and its related
    peers (same sponsor or same condition). The agents never see the whole registry."""
    t = get_trial(conn, trial_id)
    if t is None:
        return None
    ids = [r["id"] for r in conn.execute(
        "SELECT id FROM trials WHERE id!=? AND (sponsor=? OR condition=?)",
        (trial_id, t["sponsor"], t["condition"]))]
    peers = [get_trial(conn, i) for i in ids]
    return {"trial_id": trial_id, "trial": t, "publication": t["publication"],
            "peers": peers, "memory": get_memory(conn)}


# ---------- memory (derived from saved review decisions) ----------
def get_memory(conn):
    """Latest decision per finding, grouped by agent:type."""
    rows = conn.execute(
        "SELECT agent, type, decision, COUNT(*) n FROM reviews "
        "WHERE id IN (SELECT MAX(id) FROM reviews GROUP BY finding_id) "
        "GROUP BY agent, type, decision").fetchall()
    mem = {}
    for r in rows:
        key = f"{r['agent']}:{r['type']}"
        m = mem.setdefault(key, {"agent": r["agent"], "type": r["type"],
                                 "valid": 0, "false_positive": 0, "inconclusive": 0})
        m[r["decision"]] = r["n"]
    return mem


def previous_decision(conn, trial_id, agent, type_):
    r = conn.execute(
        "SELECT decision FROM reviews WHERE trial_id=? AND agent=? AND type=? ORDER BY id DESC LIMIT 1",
        (trial_id, agent, type_)).fetchone()
    return r["decision"] if r else None


# ---------- saving an audit ----------
def save_audit(conn, trial_id, result):
    cur = conn.execute(
        "INSERT INTO audits (trial_id,run_at,engine,score,risk,finding_count,analysis,trace,comparison) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (trial_id, now(), result["engine"], result["score"], result["risk"],
         len(result["final_findings"]), json.dumps(result["analysis"]),
         json.dumps(result["trace"]), json.dumps(result["comparison"])))
    audit_id = cur.lastrowid
    for f in result["final_findings"]:
        prev = previous_decision(conn, trial_id, f["agent"], f["type"])  # memory: carry decision forward
        conn.execute(
            "INSERT INTO findings (audit_id,trial_id,agent,type,severity,title,description,raw_confidence,"
            "confidence,needs_review,evidence,status,remembered) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (audit_id, trial_id, f["agent"], f["type"], f["severity"], f["title"], f["description"],
             f["raw_confidence"], f["confidence"], int(f["needs_review"]), json.dumps(f["evidence"]),
             prev or "pending", 1 if prev else 0))
    conn.commit()
    return audit_id


def finding_row(r):
    d = dict(r)
    d["evidence"] = json.loads(d["evidence"] or "{}")
    d["needs_review"] = bool(d["needs_review"])
    d["flagged"] = bool(d.get("flagged"))
    d["remembered"] = bool(d["remembered"])
    return d
