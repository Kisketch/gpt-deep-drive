#!/usr/bin/env python3
"""reason_trace.py — reasoning archive for GPT staged work (what ran, what did not, what worked).

Every staged round (explore/select/execute/audit), every checker run, and every
candidate attempt opens a trace and closes it with an outcome. States recorded:
success | failure (+lesson) | partial (+lesson) | skipped (+reason) | never-started
(implicit: listed in the task list, absent from the archive). Nothing is implied.

Usage (run with -I to isolate from workspace modules; default archive reason_traces.jsonl):
  python -I reason_trace.py start --task T --scope S [--round R] [--kind K] [--detail D]
  python -I reason_trace.py step  --task T --scope S [--round R] --detail D
      [--assumption A --because B --would-change-if W]
  python -I reason_trace.py done  --task T --scope S [--round R]
      --outcome success|failure|partial --evidence E [--lesson L] [--detail D]
  python -I reason_trace.py skip  --task T --scope S [--round R] --reason R [--considered C]
  python -I reason_trace.py invalidate --task T (--scope S | --assumption A) --reason R [--round R]
  python -I reason_trace.py report --task T [--tasks A.json] [--format text|json]
  python -I reason_trace.py gaps   --task T [--tasks A.json] [--format text|json]

Kinds: explore | select | execute | audit | checker | probe | retry (default: execute).
Rules: done requires --evidence; failure/partial require --lesson (>=10 chars);
skip/invalidate require --reason (>=10 chars); --assumption requires --because.
report/gaps exit 0 always. A reasoning run without a closed trace is treated as not run.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

EVENTS = ("trace_start", "trace_step", "trace_done", "trace_skip", "trace_invalidate")
OUTCOMES = ("success", "failure", "partial")
KINDS = ("explore", "select", "execute", "audit", "checker", "probe", "retry")
DEFAULT_TRACE = "reason_traces.jsonl"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def err(msg: str) -> int:
    print(f"[reason-trace] {msg}")
    return 1


def load_traces(path: Path) -> list:
    recs = []
    if not path.is_file():
        return recs
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            recs.append(json.loads(line))
        except json.JSONDecodeError:
            print(f"[reason-trace] WARN line {i}: not JSON, skipped.", file=sys.stderr)
    return recs


def append(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def parse_kv(args: list) -> dict:
    out: dict = {}
    i = 0
    while i < len(args):
        if args[i].startswith("--") and i + 1 < len(args):
            out[args[i][2:]] = args[i + 1]
            i += 2
        else:
            i += 1
    return out


def _map_outcome(outcome: str) -> str:
    return {"success": "DONE-SUCCESS", "partial": "PARTIAL", "failure": "FAILED"}.get(outcome, "UNFINISHED")


def scope_states(task: str, recs: list) -> dict:
    states: dict = {}
    for r in recs:
        if r.get("task") != task or r.get("event") not in EVENTS:
            continue
        s = r.get("scope", "?")
        st = states.setdefault(s, {"started": False, "outcomes": [], "lessons": [],
                                   "evidence": [], "skipped": None, "assumptions": [],
                                   "latest_event": "", "latest_outcome": ""})
        ev = r.get("event")
        st["latest_event"] = ev
        if ev == "trace_start":
            st["started"] = True
            st["latest_outcome"] = ""
        elif ev == "trace_step":
            if r.get("assumption"):
                st["assumptions"].append({
                    "assumption": r["assumption"],
                    "because": r.get("because", ""),
                    "would_change_if": r.get("would-change-if", ""),
                })
        elif ev == "trace_done":
            o = r.get("outcome", "")
            st["outcomes"].append(o)
            st["latest_outcome"] = o
            if r.get("lesson"):
                st["lessons"].append(r["lesson"])
            if r.get("evidence"):
                st["evidence"].append(r["evidence"])
        elif ev == "trace_skip":
            st["skipped"] = r.get("reason", "")
            st["latest_outcome"] = "skipped"
        elif ev == "trace_invalidate":
            st["latest_outcome"] = "invalidated"
            if r.get("reason"):
                st["lessons"].append(f"invalidated: {r['reason']}")
    result = {}
    for s, st in states.items():
        ev, lo = st["latest_event"], st["latest_outcome"]
        if ev == "trace_invalidate" or lo == "invalidated":
            state = "FAILED"
        elif ev == "trace_start":
            state = "UNFINISHED"
        elif ev == "trace_step":
            state = _map_outcome(lo) if lo in ("success", "partial", "failure") else "UNFINISHED"
        elif lo == "success":
            state = "DONE-SUCCESS"
        elif lo == "partial":
            state = "PARTIAL"
        elif lo == "failure":
            state = "FAILED"
        elif st["skipped"]:
            state = "SKIPPED"
        else:
            state = "UNFINISHED"
        result[s] = {"state": state, **st}
    return result


def cmd_report(task: str, recs: list, items, fmt: str = "text") -> int:
    states = scope_states(task, recs)
    if fmt == "json":
        checklist = []
        if items is not None:
            for it in items:
                iid = it.get("id", "?")
                cur = states.get(iid, {}).get("state", "NEVER-STARTED")
                checklist.append({"id": iid, "state": cur, "done": cur == "DONE-SUCCESS"})
        print(json.dumps({"task": task, "scopes": states, "checklist": checklist},
                         ensure_ascii=False, indent=2))
        return 0
    print(f"[reason-trace] coverage for task '{task}': {len(states)} traced scopes")
    for s in sorted(states):
        st = states[s]
        extra = ""
        if st["state"] in ("FAILED", "PARTIAL") and st["lessons"]:
            extra = f" | lesson: {st['lessons'][-1][:100]}"
        if st["state"] == "SKIPPED":
            extra = f" | reason: {(st['skipped'] or '')[:100]}"
        print(f"  {st['state']:13} {s}{extra}")
    if items is not None:
        print("[reason-trace] task checklist:")
        for it in items:
            iid = it.get("id", "?")
            ok = states.get(iid, {}).get("state") == "DONE-SUCCESS"
            cur = states.get(iid, {}).get("state", "NEVER-STARTED")
            print(f"  [{'x' if ok else ' '}] {iid} ({cur})")
    return 0


def cmd_gaps(task: str, recs: list, items, fmt: str) -> int:
    states = scope_states(task, recs)
    gaps = []
    for s, st in states.items():
        if st["state"] == "FAILED":
            gaps.append({"category": "FAILED", "scope": s,
                         "note": st["lessons"][-1] if st["lessons"] else "no lesson recorded"})
        elif st["state"] == "PARTIAL":
            gaps.append({"category": "PARTIAL", "scope": s,
                         "note": st["lessons"][-1] if st["lessons"] else "no lesson recorded"})
        elif st["state"] == "UNFINISHED":
            gaps.append({"category": "UNFINISHED", "scope": s, "note": "started but never closed"})
        elif st["state"] == "SKIPPED":
            gaps.append({"category": "SKIPPED", "scope": s, "note": (st["skipped"] or "")[:160]})
    if items is not None:
        for it in items:
            iid = it.get("id", "?")
            if states.get(iid, {}).get("state") != "DONE-SUCCESS" and iid not in states:
                gaps.append({"category": "NOT-STARTED", "scope": iid,
                             "note": it.get("kind", it.get("detail", "task item"))})
    if fmt == "json":
        print(json.dumps({"task": task, "gaps": gaps}, ensure_ascii=False, indent=2))
    else:
        if not gaps:
            print(f"[reason-trace] no open gaps for task '{task}'.")
        for g in gaps:
            print(f"  {g['category']:12} {g['scope']} — {g['note']}")
    return 0


def cmd_invalidate(task: str, trace_path: Path, kv: dict) -> int:
    reason = kv.get("reason", "")
    if len(reason.strip()) < 10:
        return err("invalidate requires --reason R (>=10 chars).")
    target_scope = kv.get("scope", "")
    target_assumption = kv.get("assumption", "")
    if not target_scope and not target_assumption:
        return err("invalidate requires --scope S or --assumption A.")
    round_ = kv.get("round", "-")
    scopes: list[str] = []
    if target_scope:
        scopes.append(target_scope)
    if target_assumption:
        recs = load_traces(trace_path)
        needle = target_assumption.strip().lower()
        for s, st in scope_states(task, recs).items():
            if any(needle in a.get("assumption", "").lower() for a in st.get("assumptions", [])):
                if s not in scopes:
                    scopes.append(s)
    if not scopes:
        print(f"[reason-trace] WARN: no scopes matched assumption '{target_assumption}' for task '{task}'.")
        return 0
    for s in scopes:
        rec = {
            "ts": now(), "task": task, "scope": s, "round": round_,
            "event": "trace_invalidate", "reason": reason,
        }
        if target_assumption:
            rec["assumption"] = target_assumption
        append(trace_path, rec)
    print(f"[reason-trace] OK: invalidated {len(scopes)} scope(s): {', '.join(scopes)}.")
    return 0


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in (
            "start", "step", "done", "skip", "invalidate", "report", "gaps"):
        print(__doc__)
        return 2
    action = sys.argv[1]
    kv = parse_kv(sys.argv[2:])
    task = kv.get("task", "")
    if not task:
        return err("missing --task T (traces are per task).")
    trace_path = Path(kv.get("trace", DEFAULT_TRACE))

    if action in ("report", "gaps"):
        recs = load_traces(trace_path)
        items = None
        if kv.get("tasks"):
            p = Path(kv["tasks"])
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except FileNotFoundError:
                print(f"[reason-trace] tasks file not found: {p}")
                return 2
            except json.JSONDecodeError as exc:
                print(f"[reason-trace] tasks file is not valid JSON: {exc}")
                return 2
            items = data.get("items", []) if isinstance(data, dict) else data
        fmt = kv.get("format", "text")
        if action == "report":
            return cmd_report(task, recs, items, fmt)
        return cmd_gaps(task, recs, items, fmt)

    if action == "invalidate":
        return cmd_invalidate(task, trace_path, kv)

    scope = kv.get("scope", "")
    if not scope:
        return err("missing --scope S (which round / attempt / checker run this is).")
    round_ = kv.get("round", "-")
    base = {"ts": now(), "task": task, "scope": scope, "round": round_}

    if action == "start":
        kind = kv.get("kind", "execute")
        if kind not in KINDS:
            return err(f"bad --kind '{kind}'. Legal: {'|'.join(KINDS)}.")
        rec = {**base, "event": "trace_start", "kind": kind}
        if kv.get("detail"):
            rec["detail"] = kv["detail"]
        append(trace_path, rec)
        print(f"[reason-trace] OK: trace opened task={task} scope={scope} kind={kind}.")
        return 0

    if action == "step":
        if not kv.get("detail"):
            return err("step requires --detail D (what was just established).")
        rec = {**base, "event": "trace_step", "detail": kv["detail"]}
        if kv.get("assumption"):
            if not kv.get("because"):
                return err("--assumption requires --because (why it is the reasonable reading).")
            rec["assumption"] = kv["assumption"]
            rec["because"] = kv["because"]
            if kv.get("would-change-if"):
                rec["would-change-if"] = kv["would-change-if"]
        append(trace_path, rec)
        print(f"[reason-trace] OK: step recorded scope={scope}.")
        return 0

    if action == "done":
        outcome = kv.get("outcome", "")
        if outcome not in OUTCOMES:
            return err(f"bad --outcome '{outcome}'. Legal: {'|'.join(OUTCOMES)}.")
        if not kv.get("evidence"):
            return err("done requires --evidence E (log path / locator / test command).")
        lesson = kv.get("lesson", "")
        if outcome in ("failure", "partial") and len(lesson.strip()) < 10:
            return err("failure/partial require --lesson L (>=10 chars, one-line lesson).")
        rec = {**base, "event": "trace_done", "outcome": outcome, "evidence": kv["evidence"]}
        if lesson:
            rec["lesson"] = lesson
        if kv.get("detail"):
            rec["detail"] = kv["detail"]
        append(trace_path, rec)
        print(f"[reason-trace] OK: scope={scope} closed as {outcome}.")
        return 0

    if action == "skip":
        reason = kv.get("reason", "")
        if len(reason.strip()) < 10:
            return err("skip requires --reason R (>=10 chars, why it stays untouched).")
        rec = {**base, "event": "trace_skip", "reason": reason}
        if kv.get("considered"):
            rec["considered"] = kv["considered"]
        append(trace_path, rec)
        print(f"[reason-trace] OK: scope={scope} marked skipped.")
        return 0

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
