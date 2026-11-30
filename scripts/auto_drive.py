#!/usr/bin/env python3
"""auto_drive.py — no-ask auto-direction mechanics for GPT staged work.

The loop never asks the user. Missing information resolves via the assumption
protocol (record assumption/because/would-change-if, proceed); empty candidate
sets park with a lesson (exit 3), never a question.

Why this exists for GPT specifically: adaptive reasoning skips Explore whenever a
shortcut is available, so direction choice must be MECHANICAL (binding ranking),
not left to model discretion. The ranking below is the procedure; the prompt only
carries it out.

Usage (run with -I, from the skill root; default trace reason_traces.jsonl):
  python -I auto_drive.py candidates --task T --tasks A.json
      [--trace reason_traces.jsonl] [--format text|json] [--out candidates.json]
  python -I auto_drive.py decide --candidates candidates.json
      [--max-cost N] [--format text|json] [--out decision.json]
  python -I auto_drive.py log-decision --round-log R.jsonl --decision decision.json

Tasks file: {"task": "T", "items": [{"id, "kind"?, "value"?, "cost"?, "deps"?[]}]}.
Ranking (binding): value desc -> cost asc -> id asc. decide exit 0 = direction chosen,
exit 3 = none viable (park with lesson, never a question).
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_TRACE = "reason_traces.jsonl"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def err(msg: str) -> int:
    print(f"[auto-drive] {msg}")
    return 1


def load_json(path_str: str, what: str):
    p = Path(path_str)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"[auto-drive] {what} file not found: {p}")
        sys.exit(2)
    except json.JSONDecodeError as exc:
        print(f"[auto-drive] {what} file is not valid JSON: {exc}")
        sys.exit(2)


def load_traces(path: Path) -> list:
    recs = []
    if not path.is_file():
        return recs
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            recs.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return recs


def scope_success(task: str, recs: list) -> tuple[set, dict]:
    ok, state = set(), {}
    for r in recs:
        if r.get("task") != task:
            continue
        s = r.get("scope", "?")
        ev = r.get("event")
        if ev == "trace_start":
            state.setdefault(s, "UNFINISHED")
        elif ev == "trace_skip":
            if state.get(s) != "DONE-SUCCESS":
                state[s] = "SKIPPED"
        elif ev == "trace_done":
            o = r.get("outcome")
            if o == "success":
                ok.add(s)
                state[s] = "DONE-SUCCESS"
            elif o == "partial" and state.get(s) != "DONE-SUCCESS":
                state[s] = "PARTIAL"
            elif o == "failure" and state.get(s) not in ("DONE-SUCCESS", "PARTIAL"):
                state[s] = "FAILED"
    return ok, state


def parse_kv(args: list) -> dict:
    out: dict = {}
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and i + 1 < len(args):
            out[a[2:]] = args[i + 1]
            i += 2
        else:
            i += 1
    return out


def cmd_candidates(kv: dict) -> int:
    task = kv.get("task", "")
    if not task:
        return err("candidates requires --task T.")
    if not kv.get("tasks"):
        return err("candidates requires --tasks A.json.")
    acc = load_json(kv["tasks"], "tasks")
    items = acc.get("items", []) if isinstance(acc, dict) else acc
    recs = load_traces(Path(kv.get("trace", DEFAULT_TRACE)))
    ok, state = scope_success(task, recs)

    cands = []
    for it in items:
        iid = it.get("id", "?")
        if iid in ok:
            continue
        cur = state.get(iid)
        base_v = it.get("value", 3)
        if cur in ("FAILED", "PARTIAL", "UNFINISHED"):
            kind, value = "retry", max(1, base_v - 1)
        else:
            kind, value = ("next", base_v)
        deps = it.get("deps", [])
        cands.append({"id": iid, "kind": kind, "target": iid,
                      "value": value, "cost": it.get("cost", 1), "deps": deps,
                      "deps_met": all(d in ok for d in deps),
                      "rationale": it.get("kind", it.get("detail", "task item"))})
    for s, st in state.items():
        if st == "SKIPPED":
            cands.append({"id": f"retry-skipped:{s}", "kind": "attempt-skipped",
                          "target": s, "value": 2, "cost": 1, "deps": [],
                          "deps_met": True, "rationale": "previously skipped scope"})

    payload = {"task": task, "candidates": cands}
    if kv.get("out"):
        Path(kv["out"]).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if kv.get("format") == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[auto-drive] {len(cands)} candidate directions for task '{task}':")
        for c in sorted(cands, key=lambda c: (-c["value"], c["cost"], c["id"])):
            flag = "" if c["deps_met"] else " [DEPS-UNMET]"
            print(f"  value={c['value']} cost={c['cost']} {c['kind']:16} "
                  f"{c['id']}{flag} — {c['rationale']}")
    return 0


def cmd_decide(kv: dict) -> int:
    if not kv.get("candidates"):
        return err("decide requires --candidates candidates.json.")
    data = load_json(kv["candidates"], "candidates")
    task = data.get("task", "?")
    cands = data.get("candidates", [])
    max_cost = float(kv["max-cost"]) if kv.get("max-cost") is not None else None

    eliminated, viable = [], []
    for c in cands:
        if not c.get("deps_met", True):
            eliminated.append({"id": c["id"], "reason": "unmet dependencies"})
        elif max_cost is not None and c.get("cost", 1) > max_cost:
            eliminated.append({"id": c["id"],
                               "reason": f"cost {c['cost']} over max-cost {kv['max-cost']}"})
        else:
            viable.append(c)
    viable.sort(key=lambda c: (-c.get("value", 0), c.get("cost", 1), c.get("id", "")))

    if not viable:
        record = {"ts": now(), "task": task, "chosen": None,
                  "eliminated": eliminated, "park": True}
        if kv.get("out"):
            Path(kv["out"]).write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if kv.get("format") == "json":
            print(json.dumps(record, ensure_ascii=False, indent=2))
        else:
            print(f"[auto-drive] PARK task '{task}': no viable candidate "
                  f"({len(eliminated)} eliminated). Write the lesson, move on.")
            for e in eliminated:
                print(f"  out: {e['id']} — {e['reason']}")
        return 3

    chosen = viable[0]
    for c in viable[1:]:
        eliminated.append({"id": c["id"],
                           "reason": f"ranked below {chosen['id']} "
                                     f"(value {c.get('value')} vs {chosen.get('value')})"})
    record = {"ts": now(), "task": task, "chosen": chosen,
              "eliminated": eliminated, "park": False}
    if kv.get("out"):
        Path(kv["out"]).write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if kv.get("format") == "json":
        print(json.dumps(record, ensure_ascii=False, indent=2))
    else:
        print(f"[auto-drive] DECIDED task '{task}': {chosen['kind']} {chosen['id']} "
              f"(value={chosen.get('value')} cost={chosen.get('cost')}).")
        print(f"  rationale: {chosen.get('rationale', '')}")
        for e in eliminated:
            print(f"  out: {e['id']} — {e['reason']}")
    return 0


def cmd_log_decision(kv: dict) -> int:
    if not kv.get("round-log") or not kv.get("decision"):
        return err("log-decision requires --round-log R.jsonl --decision decision.json.")
    decision = load_json(kv["decision"], "decision")
    if "chosen" not in decision and not decision.get("park"):
        return err("decision file carries no chosen direction and no park flag.")
    rec = {"ts": now(), "type": "auto_direction_decision", **decision}
    p = Path(kv["round-log"])
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"[auto-drive] OK: decision logged to {p}.")
    return 0


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("candidates", "decide", "log-decision"):
        print(__doc__)
        return 2
    action = sys.argv[1]
    kv = parse_kv(sys.argv[2:])
    if action == "candidates":
        return cmd_candidates(kv)
    if action == "decide":
        return cmd_decide(kv)
    return cmd_log_decision(kv)


if __name__ == "__main__":
    sys.exit(main())
