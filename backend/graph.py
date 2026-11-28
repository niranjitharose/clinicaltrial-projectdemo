"""LangGraph workflow that coordinates the six agents.

    START -> supervisor -> (selected agents, in parallel) -> merge -> ai_analysis -> END

* supervisor  : filter-first planning. Decides which agents are worth running.
* six agents  : run in parallel in one LangGraph super-step.
* merge       : applies procedural memory (past reviewer decisions) and scores risk.
* ai_analysis : explains the possible gaps in plain language.
"""
import operator
import time
import traceback
from typing import Annotated, TypedDict

import agents as A

try:
    from langgraph.graph import END, START, StateGraph
    HAVE_LANGGRAPH = True
except Exception:  # LangGraph not installed: a sequential runner keeps the app usable
    HAVE_LANGGRAPH = False


class AuditState(TypedDict, total=False):
    trial_id: str
    trial: dict
    publication: dict
    peers: list
    memory: dict
    plan: list
    findings: Annotated[list, operator.add]   # agents write here in parallel
    trace: Annotated[list, operator.add]      # agent activity log
    final_findings: list
    comparison: dict
    score: int
    risk: str
    analysis: dict


# ------------------------------------------------------------------- nodes
def supervisor_node(state):
    plan, trace = [], []
    for name, spec in A.AGENT_REGISTRY.items():
        ok, reason = spec["applies"](state)
        if ok:
            plan.append(name)
        else:
            trace.append({"agent": name, "label": spec["label"], "status": "skipped",
                          "count": 0, "ms": 0, "note": reason})
    trace.append({"agent": "supervisor", "label": "Supervisor", "status": "ok", "count": len(plan), "ms": 0,
                  "note": f"Filter-first: {len(state['peers'])} related trial(s) retrieved by SQL; "
                          f"{len(plan)} of {len(A.AGENT_REGISTRY)} agents selected."})
    return {"plan": plan, "trace": trace}


def make_agent_node(name):
    spec = A.AGENT_REGISTRY[name]

    def node(state):
        t0 = time.perf_counter()
        found = spec["fn"](state)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"findings": found,
                "trace": [{"agent": name, "label": spec["label"], "status": "ok",
                           "count": len(found), "ms": ms, "note": ""}]}
    node.__name__ = name
    return node


def merge_node(state):
    final, score, risk = A.merge_findings(state.get("findings", []), state["memory"])
    return {"final_findings": final, "score": score, "risk": risk,
            "comparison": A.compare_outcomes(state["trial"], state["publication"]),
            "trace": []}


def analysis_node(state):
    return {"analysis": A.build_analysis(state["trial"], state["final_findings"], state["score"], state["risk"])}


# ------------------------------------------------------------------- runners
_compiled = None


def build_graph():
    g = StateGraph(AuditState)
    g.add_node("supervisor", supervisor_node)
    for name in A.AGENT_REGISTRY:
        g.add_node(name, make_agent_node(name))
    g.add_node("merge", merge_node)
    g.add_node("ai_analysis", analysis_node)
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", lambda s: s["plan"], list(A.AGENT_REGISTRY))
    for name in A.AGENT_REGISTRY:
        g.add_edge(name, "merge")
    g.add_edge("merge", "ai_analysis")
    g.add_edge("ai_analysis", END)
    return g.compile()


def _apply(state, update):
    for k, v in update.items():
        if k in ("findings", "trace"):
            state[k] = state.get(k, []) + v
        else:
            state[k] = v


def _run_sequential(init):
    state = dict(init)
    _apply(state, supervisor_node(state))
    for name in state["plan"]:
        _apply(state, make_agent_node(name)(state))
    _apply(state, merge_node(state))
    _apply(state, analysis_node(state))
    return state


def run_audit(ctx):
    """Run the multi-agent audit for one trial context and return the final state."""
    global _compiled
    init = {**ctx, "findings": [], "trace": []}
    engine, result = "sequential", None
    if HAVE_LANGGRAPH:
        try:
            if _compiled is None:
                _compiled = build_graph()
            result, engine = _compiled.invoke(init), "langgraph"
        except Exception:
            traceback.print_exc()
            engine = "sequential (LangGraph error, see server log)"
    if result is None:
        result = _run_sequential(init)
    order = {"supervisor": 0, **{n: i + 1 for i, n in enumerate(A.AGENT_REGISTRY)}}
    result["trace"] = sorted(result["trace"], key=lambda x: order.get(x["agent"], 99))
    result["engine"] = engine
    return result
