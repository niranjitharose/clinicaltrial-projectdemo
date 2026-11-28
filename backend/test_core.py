"""Run with:  python test_core.py   (no FastAPI needed)"""
import os, tempfile, json
os.environ["REGITRACE_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["REGITRACE_LLM"] = "off"
import db, graph, agents

db.init_db()
conn = db.get_conn()
ids = [r["id"] for r in conn.execute("SELECT id FROM trials ORDER BY id")]
res = {}
for i in ids:
    r = graph.run_audit(db.load_context(conn, i))
    res[i] = r
    db.save_audit(conn, i, r)
    types = [f"{f['agent']}:{f['type']}" for f in r["final_findings"]]
    print(f"{i}  {r['risk']:6} {r['score']:3}  {len(types)} findings  engine={r['engine']}")
    for t in types: print("      -", t)

# expectations
clean = [i for i in ids if not res[i]["final_findings"]]
assert clean == ["DEMO-0002", "DEMO-0006", "DEMO-0012"], clean
t1 = {f["type"] for f in res["DEMO-0001"]["final_findings"]}
assert {"primary_timeframe_changed", "serious_event_unreported", "outcome_amended_after_start", "completion_delay"} <= t1, t1
assert any(f["type"] == "primary_outcome_missing" for f in res["DEMO-0005"]["final_findings"])
assert any(f["type"] == "sponsor_pattern" for f in res["DEMO-0003"]["final_findings"])
assert any(f["type"] == "no_results_no_publication" for f in res["DEMO-0004"]["final_findings"])
assert any(f["type"] == "terminated_no_reason" for f in res["DEMO-0010"]["final_findings"])
assert any(f["type"] == "overdue" for f in res["DEMO-0008"]["final_findings"])
assert any(f["type"] == "repeated_pattern" for f in res["DEMO-0009"]["final_findings"])
print("\nagent expectations OK")

# memory: reviewer marks a finding false positive -> confidence drops on re-audit, decision carried forward
row = conn.execute("SELECT * FROM findings WHERE trial_id='DEMO-0003' AND type='sponsor_pattern' ORDER BY id DESC").fetchone()
before = row["confidence"]
conn.execute("INSERT INTO reviews (finding_id,trial_id,agent,type,decision,note,reviewed_at) VALUES (?,?,?,?,?,?,?)",
             (row["id"], "DEMO-0003", "track_record", "sponsor_pattern", "false_positive", "test", db.now()))
conn.commit()
r2 = graph.run_audit(db.load_context(conn, "DEMO-0004"))
f2 = [f for f in r2["final_findings"] if f["type"] == "sponsor_pattern"][0]
print("sponsor_pattern confidence", before, "->", f2["confidence"], "factor", f2["evidence"]["memory_factor"])
assert f2["confidence"] < before
aid = db.save_audit(conn, "DEMO-0003", graph.run_audit(db.load_context(conn, "DEMO-0003")))
carried = conn.execute("SELECT status, remembered FROM findings WHERE audit_id=? AND type='sponsor_pattern'", (aid,)).fetchone()
assert carried["status"] == "false_positive" and carried["remembered"] == 1
print("memory + carry-forward OK")

c = res["DEMO-0001"]["comparison"]
print("\nDEMO-0001 comparison:")
for r in c["rows"]: print("  ", r["kind"], "|", r["registered"], "->", r["published"], "|", r["status"])
print("  added:", [a["published"] for a in c["added"]])
print("\nANALYSIS:", res["DEMO-0001"]["analysis"]["summary"])
print("\nALL TESTS PASSED")
