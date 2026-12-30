"""Pure period-close control preview; no financial postings or real approvals."""
import hashlib
import heapq
import json
import re
from datetime import date

TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")


def shape(value, keys):
    if type(value) is not dict or set(value) != set(keys.split()):
        raise ValueError("invalid object fields")
    return value


def token(value):
    if type(value) is not str or not TOKEN.fullmatch(value):
        raise ValueError("invalid opaque identifier")
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode("ascii")).hexdigest()


def rows(value, maximum=1000):
    if type(value) is not list or len(value) > maximum:
        raise ValueError("invalid or oversized array")
    return value


def hexsha(value):
    if type(value) is not str or not HEX.fullmatch(value):
        raise ValueError("invalid SHA-256 digest")
    return value


def day(value):
    if type(value) is not str:
        raise ValueError("invalid date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("invalid date") from None
    if parsed.isoformat() != value:
        raise ValueError("noncanonical date")
    return parsed


def evaluate(snapshot):
    """Evaluate a caller-attested snapshot; return preview, never release permission."""
    shape(snapshot, "period plan_version tasks actors evidence approvals")
    period = shape(snapshot["period"], "start end")
    if day(period["start"]) >= day(period["end"]):
        raise ValueError("invalid half-open period")
    version = token(snapshot["plan_version"])
    actors = {}
    for actor in rows(snapshot["actors"]):
        shape(actor, "id role")
        aid = token(actor["id"])
        if aid in actors or actor["role"] not in ("preparer", "reviewer"):
            raise ValueError("duplicate actor or unsupported role")
        actors[aid] = actor["role"]
    tasks = {}
    for task in rows(snapshot["tasks"]):
        shape(task, "id preparer dependencies evidence_ids")
        tid = token(task["id"])
        prep = token(task["preparer"])
        deps = [token(x) for x in rows(task["dependencies"])]
        evid = [token(x) for x in rows(task["evidence_ids"])]
        if tid in tasks or actors.get(prep) != "preparer" or not evid:
            raise ValueError("invalid duplicate task, preparer or empty evidence contract")
        if len(set(deps)) != len(deps) or len(set(evid)) != len(evid):
            raise ValueError("duplicate dependency or evidence requirement")
        tasks[tid] = (prep, sorted(deps), sorted(evid))
    if not tasks:
        raise ValueError("no controls")
    for _, deps, _ in tasks.values():
        if any(x not in tasks for x in deps):
            raise ValueError("unknown dependency")
    # Deterministic topological sort, O((V + E) log V) upper bound.
    indegree = {t: len(deps) for t, (_, deps, _) in tasks.items()}
    children = {t: [] for t in tasks}
    for t, (_, deps, _) in tasks.items():
        for dep in deps:
            children[dep].append(t)
    ready = [t for t, degree in indegree.items() if degree == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        t = heapq.heappop(ready)
        order.append(t)
        for child in children[t]:
            indegree[child] -= 1
            if indegree[child] == 0:
                heapq.heappush(ready, child)
    if len(order) != len(tasks):
        raise ValueError("cyclic dependency")

    evidence = {}
    for e in rows(snapshot["evidence"]):
        shape(e, "id task_id content sha256")
        eid, tid = token(e["id"]), token(e["task_id"])
        sha = hexsha(e["sha256"])
        if tid not in tasks or eid not in tasks[tid][2] or (tid, eid) in evidence:
            raise ValueError("unknown or duplicate evidence")
        if type(e["content"]) is not str:
            raise ValueError("invalid evidence")
        try:
            payload = e["content"].encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("invalid evidence encoding") from None
        if not payload or len(payload) > 100_000:
            raise ValueError("empty or oversized evidence")
        evidence[(tid, eid)] = (sha, hashlib.sha256(payload).hexdigest() == sha)

    approvals = {}
    for a in rows(snapshot["approvals"]):
        shape(a, "task_id reviewer binding_sha256")
        tid, rid = token(a["task_id"]), token(a["reviewer"])
        binding = hexsha(a["binding_sha256"])
        if tid not in tasks or tid in approvals:
            raise ValueError("unknown or duplicate approval")
        approvals[tid] = (rid, binding)

    results = {}
    for tid in order:
        prep, deps, evid = tasks[tid]
        missing = [e for e in evid if (tid, e) not in evidence]
        tampered = [e for e in evid if (tid, e) in evidence and not evidence[(tid, e)][1]]
        blocked = [d for d in deps if results[d]["status"] != "approved_preview"]
        out = {"task_id": tid, "missing_evidence": missing, "tampered_evidence": tampered,
               "blocked_dependencies": blocked, "binding_sha256": None, "approval_sha256": None}
        if missing or tampered or blocked:
            out["status"] = "blocked"
        else:
            body = {"period": period, "plan_version": version, "task_id": tid, "preparer": prep,
                    "evidence": {e: evidence[(tid, e)][0] for e in evid},
                    "dependencies": {d: results[d]["approval_sha256"] for d in deps}}
            binding = digest(body)
            out["binding_sha256"] = binding
            a = approvals.get(tid)
            if a is None:
                out["status"] = "awaiting_review"
            elif actors.get(a[0]) != "reviewer" or a[0] == prep:
                out["status"] = "invalid_reviewer"
            elif a[1] != binding:
                out["status"] = "stale_approval"
            else:
                out["status"] = "approved_preview"
                out["approval_sha256"] = digest({"binding_sha256": binding, "reviewer": a[0]})
        results[tid] = out
    return {"period": period, "plan_version": version, "controls": list(results.values()),
            "all_controls_approved_preview": all(x["status"] == "approved_preview" for x in results.values()),
            "close_authorized": False}
