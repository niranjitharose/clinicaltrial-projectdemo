"""The six specialist agents, outcome comparison, merging and AI explanation.

Everything here is a pure function of its input (no database access), which makes
the agents safe to run in parallel inside LangGraph and easy to test."""
import math
import re
from collections import Counter
from datetime import date

import llm

# ----------------------------------------------------------------- text helpers
STOP = set("""a an the of in at to from and or for with by on after during over per vs versus than as is are
was were be change changes baseline mean total score scores week weeks day days month months year years hour
hours rate level levels value values using use used""".split())
UNIT_DAYS = {"hour": 1 / 24, "day": 1, "week": 7, "month": 30, "year": 365}


def _stem(w):
    for suf in ("ations", "ation", "ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def tokens(text):
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {_stem(w) for w in words if w not in STOP and not w.isdigit()}


def similarity(a, b):
    """Blend of overlap coefficient and Jaccard on keyword sets (0..1)."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    return round(0.5 * inter / min(len(ta), len(tb)) + 0.5 * inter / len(ta | tb), 2)


def timepoints(text):
    t = (text or "").lower()
    out = set()
    for n, u in re.findall(r"(\d+(?:\.\d+)?)\s*[- ]?(hour|day|week|month|year)s?", t):
        out.add(round(float(n) * UNIT_DAYS[u], 2))
    for u, n in re.findall(r"(day|week|month|year)s?\s+(\d+)", t):
        out.add(round(float(n) * UNIT_DAYS[u], 2))
    return out


def d(s):
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


MATCH = 0.5

# ------------------------------------------------------- outcome comparison
def compare_outcomes(trial, pub):
    """Registered outcomes vs outcomes reported in the publication."""
    registered = [("Primary", o) for o in trial["registered_primary"]] + \
                 [("Secondary", o) for o in trial["registered_secondary"]]
    if not pub:
        return {"has_publication": False,
                "rows": [{"kind": k, "registered": o, "published": None, "similarity": 0.0,
                          "status": "No publication"} for k, o in registered],
                "added": [], "summary": {"primary_total": len(trial["registered_primary"]),
                                         "primary_reported": 0, "secondary_total": len(trial["registered_secondary"]),
                                         "secondary_reported": 0, "added": 0}}
    reported = pub["reported_outcomes"]
    rows = []
    for kind, reg in registered:
        best, best_sim = None, 0.0
        for p in reported:
            s = similarity(reg, p)
            if s > best_sim:
                best, best_sim = p, s
        if best_sim >= MATCH:
            tr, tp = timepoints(reg), timepoints(best)
            status = "Timeframe changed" if tr and tp and tr != tp else "Reported"
        else:
            best, status = None, "Not reported"
        rows.append({"kind": kind, "registered": reg, "published": best,
                     "similarity": best_sim, "status": status})
    added = []
    for p in reported:
        best_sim = max([similarity(p, r) for _, r in registered] or [0.0])
        if best_sim < MATCH:
            added.append({"published": p, "similarity": best_sim})
    prim = [r for r in rows if r["kind"] == "Primary"]
    sec = [r for r in rows if r["kind"] == "Secondary"]
    ok = lambda rs: sum(1 for r in rs if r["status"] != "Not reported")
    return {"has_publication": True, "rows": rows, "added": added,
            "summary": {"primary_total": len(prim), "primary_reported": ok(prim),
                        "secondary_total": len(sec), "secondary_reported": ok(sec), "added": len(added)}}


def finding(agent, type_, severity, confidence, title, description, evidence=None):
    return {"agent": agent, "type": type_, "severity": severity, "raw_confidence": round(confidence, 2),
            "title": title, "description": description, "evidence": evidence or {}}


# ------------------------------------------------------------------ the agents
def broken_promises(s):
    """Registered outcomes vs reported outcomes."""
    cmp_ = compare_outcomes(s["trial"], s["publication"])
    out = []
    for r in cmp_["rows"]:
        if r["kind"] == "Primary" and r["status"] == "Not reported":
            out.append(finding("broken_promises", "primary_outcome_missing", "high", 0.85,
                               "Registered primary outcome not found in publication",
                               f"The primary outcome \"{r['registered']}\" was registered but the publication does not report it.",
                               {"registered": r["registered"], "best_match_similarity": r["similarity"]}))
        elif r["kind"] == "Primary" and r["status"] == "Timeframe changed":
            out.append(finding("broken_promises", "primary_timeframe_changed", "medium", 0.70,
                               "Primary outcome reported at a different time point",
                               f"\"{r['registered']}\" was reported as \"{r['published']}\" with a different time point.",
                               {"registered": r["registered"], "published": r["published"]}))
    sec_missing = [r["registered"] for r in cmp_["rows"] if r["kind"] == "Secondary" and r["status"] == "Not reported"]
    if sec_missing:
        out.append(finding("broken_promises", "secondary_outcome_missing", "low", 0.50,
                           "Registered secondary outcome(s) not reported",
                           f"{len(sec_missing)} registered secondary outcome(s) do not appear in the publication.",
                           {"outcomes": sec_missing}))
    if cmp_["added"]:
        out.append(finding("broken_promises", "outcome_added", "medium", 0.60,
                           "Outcome reported that was never registered",
                           f"The publication reports {len(cmp_['added'])} outcome(s) that were not pre-registered.",
                           {"outcomes": [a["published"] for a in cmp_["added"]]}))
    return out


def missing_results(s):
    """Finished trials with nothing public."""
    t, pub = s["trial"], s["publication"]
    if t["status"] not in ("Completed", "Terminated", "Withdrawn"):
        return []
    out = []
    end = d(t["actual_completion"])
    age = (date.today() - end).days if end else None
    if not t["results_posted"] and not pub:
        if age is None or age > 365:
            out.append(finding("missing_results", "no_results_no_publication", "high", 0.90,
                               "Trial finished but no results are publicly available",
                               f"Status is {t['status']}; no results are posted in the registry and no linked publication was found"
                               + (f" ({age // 30} months after completion)." if age else "."),
                               {"days_since_completion": age}))
        else:
            out.append(finding("missing_results", "results_not_yet_due", "medium", 0.60,
                               "No results yet (within the 12-month window)",
                               "No results are available, but the 12-month reporting window may still be open.",
                               {"days_since_completion": age}))
    elif not t["results_posted"] and pub:
        out.append(finding("missing_results", "no_registry_results", "low", 0.50,
                           "Published, but results not posted in the registry",
                           "A publication exists, but the registry entry has no results section.",
                           {"pmid": pub["pmid"]}))
    if t["status"] == "Terminated" and not t["why_stopped"]:
        out.append(finding("missing_results", "terminated_no_reason", "medium", 0.70,
                           "Trial terminated without a stated reason",
                           "The registry does not explain why this trial was stopped early.", {}))
    return out


def _unreported(t):
    return t["status"] in ("Completed", "Terminated") and not t["results_posted"] and not t["publication"]


def track_record(s):
    """Reporting history of the same sponsor."""
    t = s["trial"]
    mine = [t] + [p for p in s["peers"] if p["sponsor"] == t["sponsor"]]
    done = [x for x in mine if x["status"] in ("Completed", "Terminated")]
    bad = [x for x in done if _unreported(x)]
    if len(done) >= 3 and len(bad) / len(done) >= 0.5:
        rate = len(bad) / len(done)
        return [finding("track_record", "sponsor_pattern", "medium", min(0.9, 0.45 + 0.4 * rate),
                        "Sponsor has a poor reporting history",
                        f"{len(bad)} of {len(done)} finished trials by {t['sponsor']} have no results and no publication.",
                        {"sponsor": t["sponsor"], "unreported_trials": [x["id"] for x in bad],
                         "finished_trials": len(done)})]
    return []


def _vec(t):
    text = " ".join([t["title"], t["condition"]] + t["registered_primary"])
    words = re.findall(r"[a-z0-9]+", text.lower())
    return Counter(_stem(w) for w in words if w not in STOP and len(w) >= 3 and not w.isdigit())


def _cos(a, b):
    num = sum(a[k] * b[k] for k in a if k in b)
    den = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return num / den if den else 0.0


def _has_gap(t):
    pub = t["publication"]
    if pub is None:
        return t["status"] in ("Completed", "Terminated") and not t["results_posted"]
    return any(r["status"] == "Not reported"
               for r in compare_outcomes(t, pub)["rows"] if r["kind"] == "Primary")


def pattern_finder(s):
    """Similar trials that show the same kind of gap (semantic similarity)."""
    t = s["trial"]
    if not _has_gap(t):
        return []
    v = _vec(t)
    sims = []
    for p in s["peers"]:
        sim = _cos(v, _vec(p)) + (0.25 if p["condition"] == t["condition"] else 0) \
              + (0.15 if p["sponsor"] == t["sponsor"] else 0)
        if sim >= 0.35 and _has_gap(p):
            sims.append({"trial_id": p["id"], "title": p["title"], "similarity": round(min(sim, 1.0), 2)})
    if not sims:
        return []
    sims.sort(key=lambda x: -x["similarity"])
    return [finding("pattern_finder", "repeated_pattern", "low", min(0.7, 0.4 + 0.1 * len(sims)),
                    "Similar trials show the same reporting gap",
                    f"{len(sims)} similar trial(s) also have unreported results or unreported primary outcomes.",
                    {"similar_trials": sims[:3]})]


def _mentioned(term, text_tokens):
    tt = tokens(term)
    return bool(tt) and tt <= text_tokens


def side_effect_checker(s):
    """Serious adverse events in the registry vs the publication."""
    t, pub = s["trial"], s["publication"]
    if not pub:
        return []
    text = tokens(pub["abstract"] + " " + " ".join(pub["reported_adverse_events"]))
    missing = [ae["term"] for ae in t["registry_adverse_events"]
               if ae["serious"] and not _mentioned(ae["term"], text)]
    if not missing:
        return []
    return [finding("side_effect_checker", "serious_event_unreported", "high", 0.80,
                    "Serious adverse event(s) not mentioned in the publication",
                    "The registry lists serious adverse events that the linked publication abstract does not mention: "
                    + ", ".join(missing) + ".", {"events": missing})]


def timeline_analyst(s):
    """Delays, date changes and amendments."""
    t, out = s["trial"], []
    planned, actual, start, today = d(t["planned_completion"]), d(t["actual_completion"]), d(t["start_date"]), date.today()
    if t["status"] == "Completed" and planned and actual and (actual - planned).days > 180:
        delay = (actual - planned).days
        out.append(finding("timeline_analyst", "completion_delay", "high" if delay > 365 else "medium",
                           0.70 if delay > 365 else 0.60, "Trial finished much later than planned",
                           f"Completion was {delay} days after the planned date.", {"delay_days": delay}))
    elif t["status"] in ("Recruiting", "Active, not recruiting") and planned and planned < today:
        over = (today - planned).days
        out.append(finding("timeline_analyst", "overdue", "high" if over > 365 else "medium",
                           0.70 if over > 365 else 0.60, "Planned completion date has passed",
                           f"The trial is still marked '{t['status']}' {over} days after its planned completion date.",
                           {"overdue_days": over}))
    date_changes = [a for a in t["amendments"] if "date" in a["change"].lower() and "completion" in a["change"].lower()]
    if len(date_changes) >= 2:
        out.append(finding("timeline_analyst", "repeated_date_changes", "medium", 0.60,
                           "Completion date was changed repeatedly",
                           f"The planned completion date was amended {len(date_changes)} times.", {"amendments": date_changes}))
    late = [a for a in t["amendments"] if "outcome" in a["change"].lower() and start and d(a["date"]) and d(a["date"]) > start]
    if late:
        out.append(finding("timeline_analyst", "outcome_amended_after_start", "high", 0.75,
                           "Outcome changed after the trial started",
                           "The registry history shows an outcome-related amendment after the start date.",
                           {"amendments": late}))
    return out


# --------------------------------------------------------------- agent registry
def _needs_pub(s):
    return (True, "") if s["publication"] else (False, "No linked publication to compare against")


def _needs_pub_ae(s):
    if not s["publication"]:
        return False, "No linked publication to compare against"
    return (True, "") if s["trial"]["registry_adverse_events"] else (False, "No adverse events in registry")


def _finished(s):
    ok = s["trial"]["status"] in ("Completed", "Terminated", "Withdrawn")
    return (True, "") if ok else (False, f"Trial is '{s['trial']['status']}', not finished")


ALWAYS = lambda s: (True, "")

AGENT_REGISTRY = {
    "broken_promises":     {"label": "Broken Promises",     "fn": broken_promises,     "applies": _needs_pub},
    "missing_results":     {"label": "Missing Results",     "fn": missing_results,     "applies": _finished},
    "track_record":        {"label": "Track Record",        "fn": track_record,        "applies": ALWAYS},
    "pattern_finder":      {"label": "Pattern Finder",      "fn": pattern_finder,      "applies": ALWAYS},
    "side_effect_checker": {"label": "Side Effect Checker", "fn": side_effect_checker, "applies": _needs_pub_ae},
    "timeline_analyst":    {"label": "Timeline Analyst",    "fn": timeline_analyst,    "applies": ALWAYS},
}

# --------------------------------------------------------------- memory + merge
def memory_factor(m):
    """Learned adjustment from past reviewer decisions (Laplace-smoothed)."""
    if not m:
        return 1.0
    n = m.get("valid", 0) + m.get("false_positive", 0)
    if n == 0:
        return 1.0
    return round(0.5 + (m.get("valid", 0) + 1) / (n + 2), 2)


SEV_W = {"high": 3, "medium": 2, "low": 1}
SEV_ORDER = {"high": 0, "medium": 1, "low": 2}
REVIEW_BELOW = 0.70


def merge_findings(raw, memory):
    """Apply procedural memory to confidence, compute risk score."""
    final = []
    for f in raw:
        m = memory.get(f"{f['agent']}:{f['type']}")
        factor = memory_factor(m)
        f = dict(f)
        f["confidence"] = min(0.99, round(f["raw_confidence"] * factor, 2))
        f["evidence"] = dict(f["evidence"], memory_factor=factor,
                             memory_counts={k: m[k] for k in ("valid", "false_positive", "inconclusive")} if m else None)
        f["needs_review"] = f["confidence"] < REVIEW_BELOW
        final.append(f)
    final.sort(key=lambda f: (SEV_ORDER[f["severity"]], -f["confidence"]))
    score = min(100, round(sum(SEV_W[f["severity"]] * f["confidence"] for f in final) * 8))
    risk = "Low" if score < 25 else "Medium" if score < 50 else "High"
    return final, score, risk


# --------------------------------------------------------------- AI analysis
EXPLAIN = {
    "primary_outcome_missing": ("A registered primary outcome is the main question a trial promised to answer. If it is missing from the paper, readers cannot tell whether it was measured and not favourable, or simply left out.",
                                "Ask the authors or journal where the registered primary outcome is reported."),
    "primary_timeframe_changed": ("The same measure was reported at a different time point than registered. This can make results look better than the original plan would have.",
                                  "Check the registry history for the reason and whether the change was made before data analysis."),
    "secondary_outcome_missing": ("Some secondary outcomes were registered but are not in the publication. This is common, but a pattern of silence can hide unfavourable findings.",
                                  "Look for a supplement, a second paper or registry results for these outcomes."),
    "outcome_added": ("The paper reports outcomes that were never registered. These may be exploratory, but unregistered outcomes can be chosen after seeing the data.",
                      "Check whether the paper labels these outcomes as exploratory or post hoc."),
    "no_results_no_publication": ("The trial is finished but nothing is public. Participants took part so that the results would add to medical knowledge, so unpublished trials are a waste and can bias the evidence.",
                                  "Contact the sponsor or investigator and check other journals and conference abstracts."),
    "results_not_yet_due": ("No results are available yet, but the trial finished recently and the 12-month reporting window may still be open.",
                            "Re-check after the reporting deadline."),
    "no_registry_results": ("A paper exists but the registry has no results section. Registry results are more complete and easier to audit than papers.",
                            "Ask the sponsor to post results in the registry."),
    "terminated_no_reason": ("Stopping a trial early without an explanation makes it impossible to judge whether the reason was safety, futility or funding.",
                             "Ask the sponsor for the termination reason and any data collected."),
    "sponsor_pattern": ("One unreported trial may be an accident. Several unreported trials by the same sponsor suggest a pattern.",
                        "Compare with the sponsor's other trials and consider this finding at portfolio level, not per trial."),
    "repeated_pattern": ("Similar trials show the same gap, which may point to a shared cause such as the same drug programme or team.",
                         "Review the similar trials together."),
    "serious_event_unreported": ("The registry lists serious adverse events that the paper abstract does not mention. Incomplete safety reporting can mislead clinicians.",
                                 "Read the full paper and supplement to check whether these events are reported there."),
    "completion_delay": ("Large delays can be caused by slow recruitment, funding problems or protocol changes, and are worth understanding.",
                         "Check the registry history for the reasons."),
    "overdue": ("The trial is still marked as running after its planned end date and the registry may be out of date.",
                "Ask the sponsor to update the registry status."),
    "repeated_date_changes": ("Moving the completion date several times can signal problems with recruitment or conduct.",
                              "Review the amendment history."),
    "outcome_amended_after_start": ("Changing an outcome after a trial has started is a classic warning sign of selective reporting, unless it is well justified and dated before the data were seen.",
                                    "Compare the original and amended outcomes and check the stated reason."),
}


def build_analysis(trial, findings, score, risk):
    points = []
    for f in findings:
        why, nxt = EXPLAIN.get(f["type"], ("", ""))
        mem = f["evidence"].get("memory_counts")
        note = None
        if mem and (mem["valid"] or mem["false_positive"]):
            note = (f"Memory: reviewers marked this kind of finding valid {mem['valid']}x and false positive "
                    f"{mem['false_positive']}x, so confidence was adjusted by x{f['evidence']['memory_factor']}.")
        points.append({"agent": f["agent"], "type": f["type"], "title": f["title"], "severity": f["severity"],
                       "confidence": f["confidence"], "explanation": why, "next_step": nxt, "memory_note": note})
    if not findings:
        summary = (f"No possible gaps were found for {trial['id']}. The registered outcomes, results and timeline "
                   "look consistent with the available records.")
    else:
        top = ", ".join(sorted({f["title"].lower() for f in findings[:2]}))
        summary = (f"{trial['id']} has a {risk.lower()} risk score ({score}/100) with {len(findings)} possible gap(s). "
                   f"The most important are: {top}. These are flags for human review, not proof of wrongdoing.")
    source = "rule-based"
    if findings:
        prompt = (
            "You are helping a research-integrity reviewer. In 3 to 4 plain sentences, explain what information "
            "may be missing for this clinical trial and why it matters. Do not accuse anyone; say these are "
            "possible gaps that need checking.\n\n"
            f"Trial: {trial['title']} (sponsor: {trial['sponsor']}, status: {trial['status']})\n"
            "Findings:\n" + "\n".join(f"- {f['title']}: {f['description']}" for f in findings))
        text = llm.generate(prompt)
        if text:
            summary, source = text, f"local LLM ({llm.MODEL})"
    return {"summary": summary, "points": points, "source": source,
            "disclaimer": "Illustrative analysis of possible gaps only. It is not a clinical judgement or a finding of research misconduct, and a human reviewer must confirm each point."}
