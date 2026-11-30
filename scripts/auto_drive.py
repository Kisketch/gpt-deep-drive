#!/usr/bin/env python3
"""auto_drive.py — no-ask auto-direction mechanics for GPT staged work.

The loop never asks the user. Missing information resolves via the assumption
protocol (record assumption/because/would-change-if, proceed); empty candidate
sets park with a lesson (exit 3), never a question.

Why this exists for GPT specifically: adaptive reasoning skips Explore whenever a
shortcut is available, so direction choice must be MECHANICAL (binding ranking),
not left to model discretion. The ranking below is the procedure; the prompt only
carries it out.

Subcommands (run with -I, from the skill root; default trace reason_traces.jsonl):
  candidates  --task T --tasks A.json [--trace ...] [--learned L.json]
      [--format text|json] [--out C.json]
  decide      --candidates C.json [--max-cost N] [--fanout K]
      [--format text|json] [--out D.json]
  log-decision --round-log R.jsonl --decision D.json
  learn       --task T [--trace ...] [--format text|json] [--out L.json]
  effort      --task T --kind K [--trace ...] [--last-outcome O]
      [--format text|json] [--out E.json]
  fanout      --decision D.json --lanes K [--format text|json] [--out F.json]
  adjudicate  --fanout F.json --results R.json [--format text|json] [--out A.json]
  converge    --task T [--trace ...] [--window K] [--format text|json]
  run         --task T --tasks A.json [--trace ...] [--round-log R.jsonl]
      [--rounds N] [--lanes K] [--window K] [--max-cost N] [--kind K]
      [--execute CMD] [--format text|json]

Tasks file: {"task": "T", "items": [{"id, "kind"?, "value"?, "cost"?, "deps"?[]}]}.
Ranking (binding): learned-value desc -> cost asc -> id asc.
decide exit 0 = direction(s) chosen, exit 3 = none viable (park with lesson).
run exit 0 = progress or rounds exhausted, exit 3 = parked.

Effort ladder (GPT-specific): low -> medium -> high -> xhigh. Cost weights follow
token-cache.md economics: proof/math start high, long-agentic/refactor start xhigh;
retrieval/format start low, code/debug start medium. Failure steps up one rung +
reframes; two straight successes step down one rung to save quota. Every step is
recorded, never silent.
"""
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_TRACE = "reason_traces.jsonl"
FAIL_PENALTY = 2

EFFORT_LADDER = ["low", "medium", "high", "xhigh"]
KIND_BASE_EFFORT = {
    "proof": "high",
    "math": "high",
    "reasoning": "high",
    "agentic": "xhigh",
    "refactor": "xhigh",
    "code": "medium",
    "debug": "medium",
    "retrieval": "low",
    "format": "low",
    "rewrite": "low",
}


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


def save_json(path_str: str, payload: dict) -> None:
    p = Path(path_str)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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


def scope_stats(task: str, recs: list) -> dict:
    stats: dict = {}
    for r in recs:
        if r.get("task") != task:
            continue
        ev = r.get("event")
        if ev not in ("trace_start", "trace_step", "trace_done", "trace_skip"):
            continue
        s = r.get("scope", "?")
        st = stats.setdefault(s, {"started": False, "fails": 0, "successes": 0,
                                  "partials": 0, "lessons": [], "evidence": [],
                                  "skipped": None})
        if ev == "trace_start":
            st["started"] = True
        elif ev == "trace_done":
            o = r.get("outcome")
            if o == "success":
                st["successes"] += 1
            elif o == "partial":
                st["partials"] += 1
            elif o == "failure":
                st["fails"] += 1
            if r.get("lesson"):
                st["lessons"].append(r["lesson"])
            if r.get("evidence"):
                st["evidence"].append(r["evidence"])
        elif ev == "trace_skip":
            if not st["successes"]:
                st["skipped"] = r.get("reason", "")
    result = {}
    for s, st in stats.items():
        if st["successes"]:
            state = "DONE-SUCCESS"
        elif st["partials"]:
            state = "PARTIAL"
        elif st["fails"]:
            state = "FAILED"
        elif st["skipped"]:
            state = "SKIPPED"
        elif st["started"]:
            state = "UNFINISHED"
        else:
            state = "UNFINISHED"
        result[s] = {"state": state, **st}
    return result


def scope_success(task: str, recs: list) -> tuple[set, dict]:
    stats = scope_stats(task, recs)
    ok = {s for s, st in stats.items() if st["state"] == "DONE-SUCCESS"}
    return ok, {s: st["state"] for s, st in stats.items()}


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


def learned_adjustment(scope: str, st: dict) -> tuple[int, str]:
    fails = st.get("fails", 0)
    if fails >= 3:
        return -FAIL_PENALTY - (fails - 3), f"{fails} same-scope failures: deprioritize, switch approach"
    if fails in (1, 2):
        return -1, f"{fails} recorded failure(s): retry lower with the lesson applied"
    if st.get("partials", 0):
        return 0, "partial progress recorded: continue with the recorded lesson"
    return 0, ""


def cmd_learn(kv: dict) -> int:
    task = kv.get("task", "")
    if not task:
        return err("learn requires --task T.")
    recs = load_traces(Path(kv.get("trace", DEFAULT_TRACE)))
    stats = scope_stats(task, recs)
    learned = {}
    for s, st in stats.items():
        delta, reason = learned_adjustment(s, st)
        learned[s] = {"state": st["state"], "fails": st["fails"],
                      "successes": st["successes"], "partials": st["partials"],
                      "delta": delta, "reason": reason or "no adjustment",
                      "last_lesson": st["lessons"][-1] if st["lessons"] else ""}
    payload = {"task": task, "learned": learned}
    if kv.get("out"):
        save_json(kv["out"], payload)
    if kv.get("format") == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[auto-drive] learned adjustments for task '{task}':")
        for s in sorted(learned):
            l = learned[s]
            print(f"  {l['state']:13} {s}: delta={l['delta']:+d} — {l['reason']}")
    return 0


def apply_learned(base_value: int, scope: str, learned: dict) -> tuple[int, str]:
    adj = learned.get(scope, {})
    return max(1, base_value + adj.get("delta", 0)), adj.get("reason", "")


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
    stats = scope_stats(task, recs)
    learned = {}
    if kv.get("learned"):
        learned = load_json(kv["learned"], "learned").get("learned", {})

    cands = []
    for it in items:
        iid = it.get("id", "?")
        if iid in ok:
            continue
        cur = state.get(iid)
        base_v = it.get("value", 3)
        kind = "retry" if cur in ("FAILED", "PARTIAL", "UNFINISHED") else "next"
        if kind == "retry":
            base_v = max(1, base_v - 1)
        value, why = apply_learned(base_v, iid, learned)
        rationale = it.get("kind", it.get("detail", "task item"))
        if why and why != "no adjustment":
            rationale += f" [learned: {why}]"
        cands.append({"id": iid, "kind": kind, "target": iid,
                      "value": value, "cost": it.get("cost", 1),
                      "deps": it.get("deps", []),
                      "deps_met": all(d in ok for d in it.get("deps", [])),
                      "rationale": rationale})
    for s, st in stats.items():
        if st["state"] == "SKIPPED":
            value, why = apply_learned(2, s, learned)
            rationale = "previously skipped scope"
            if why and why != "no adjustment":
                rationale += f" [learned: {why}]"
            cands.append({"id": f"retry-skipped:{s}", "kind": "attempt-skipped",
                          "target": s, "value": value, "cost": 1, "deps": [],
                          "deps_met": True, "rationale": rationale})

    payload = {"task": task, "candidates": cands}
    if kv.get("out"):
        save_json(kv["out"], payload)
    if kv.get("format") == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[auto-drive] {len(cands)} candidate directions for task '{task}':")
        for c in sorted(cands, key=lambda c: (-c["value"], c["cost"], c["id"])):
            flag = "" if c["deps_met"] else " [DEPS-UNMET]"
            print(f"  value={c['value']} cost={c['cost']} {c['kind']:16} "
                  f"{c['id']}{flag} — {c['rationale']}")
    return 0


def rank_key(c: dict):
    return (-c.get("value", 0), c.get("cost", 1), c.get("id", ""))


def cmd_decide(kv: dict) -> int:
    if not kv.get("candidates"):
        return err("decide requires --candidates candidates.json.")
    data = load_json(kv["candidates"], "candidates")
    task = data.get("task", "?")
    cands = data.get("candidates", [])
    max_cost = float(kv["max-cost"]) if kv.get("max-cost") is not None else None
    fanout = int(kv.get("fanout", "1"))

    eliminated, viable = [], []
    for c in cands:
        if not c.get("deps_met", True):
            eliminated.append({"id": c["id"], "reason": "unmet dependencies"})
        elif max_cost is not None and c.get("cost", 1) > max_cost:
            eliminated.append({"id": c["id"],
                               "reason": f"cost {c['cost']} over max-cost {kv['max-cost']}"})
        else:
            viable.append(c)
    viable.sort(key=rank_key)

    if not viable:
        record = {"ts": now(), "task": task, "chosen": None, "lanes": [],
                  "eliminated": eliminated, "park": True}
        if kv.get("out"):
            save_json(kv["out"], record)
        if kv.get("format") == "json":
            print(json.dumps(record, ensure_ascii=False, indent=2))
        else:
            print(f"[auto-drive] PARK task '{task}': no viable candidate "
                  f"({len(eliminated)} eliminated). Write the lesson, move on.")
            for e in eliminated:
                print(f"  out: {e['id']} — {e['reason']}")
        return 3

    lanes = viable[:max(1, fanout)]
    for c in viable[max(1, fanout):]:
        eliminated.append({"id": c["id"],
                           "reason": f"ranked below lane cutoff ({lanes[-1]['id']})"})
    record = {"ts": now(), "task": task, "chosen": lanes[0], "lanes": lanes,
              "eliminated": eliminated, "park": False}
    if kv.get("out"):
        save_json(kv["out"], record)
    if kv.get("format") == "json":
        print(json.dumps(record, ensure_ascii=False, indent=2))
    else:
        names = ", ".join(f"{c['kind']} {c['id']}" for c in lanes)
        print(f"[auto-drive] DECIDED task '{task}': {len(lanes)} lane(s): {names}.")
        print(f"  rationale: {lanes[0].get('rationale', '')}")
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


def cmd_effort(kv: dict) -> int:
    task = kv.get("task", "")
    kind = kv.get("kind", "code")
    if not task:
        return err("effort requires --task T.")
    recs = load_traces(Path(kv.get("trace", DEFAULT_TRACE)))
    stats = scope_stats(task, recs)
    last_outcome = kv.get("last-outcome", "")
    if not last_outcome:
        seq = [r for r in recs if r.get("task") == task and r.get("event") == "trace_done"]
        last_outcome = seq[-1].get("outcome", "") if seq else ""
    consec_success = 0
    for r in reversed([r for r in recs
                       if r.get("task") == task and r.get("event") == "trace_done"]):
        if r.get("outcome") == "success":
            consec_success += 1
        else:
            break
    base = KIND_BASE_EFFORT.get(kind, "medium")
    idx = EFFORT_LADDER.index(base)
    action = f"base effort for kind '{kind}'"
    if last_outcome == "failure":
        idx = min(len(EFFORT_LADDER) - 1, idx + 1)
        action = "step UP one rung after failure + reframe the approach"
    elif consec_success >= 2 and idx > 0:
        idx = idx - 1
        action = f"step DOWN one rung after {consec_success} straight successes (save quota)"
    effort = EFFORT_LADDER[idx]
    payload = {"task": task, "kind": kind, "effort": effort,
               "last_outcome": last_outcome or "none",
               "consecutive_successes": consec_success, "action": action}
    if kv.get("out"):
        save_json(kv["out"], payload)
    if kv.get("format") == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[auto-drive] effort for task '{task}' (kind={kind}): {effort}")
        print(f"  last_outcome={last_outcome or 'none'} "
              f"consecutive_successes={consec_success} → {action}")
    return 0


def cmd_fanout(kv: dict) -> int:
    if not kv.get("decision"):
        return err("fanout requires --decision decision.json.")
    lanes_n = int(kv.get("lanes", "3"))
    decision = load_json(kv["decision"], "decision")
    lanes = decision.get("lanes") or ([decision["chosen"]] if decision.get("chosen") else [])
    lanes = lanes[:max(1, lanes_n)]
    if not lanes:
        return err("decision carries no lanes (parked?). Nothing to fan out.")
    payload = {"ts": now(), "task": decision.get("task", "?"), "lanes": [
        {"lane": i + 1, "candidate": c} for i, c in enumerate(lanes)]}
    if kv.get("out"):
        save_json(kv["out"], payload)
    if kv.get("format") == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[auto-drive] fanned out to {len(payload['lanes'])} lane(s):")
        for lane in payload["lanes"]:
            c = lane["candidate"]
            print(f"  lane {lane['lane']}: {c['kind']} {c['id']}")
    return 0


def cmd_adjudicate(kv: dict) -> int:
    if not kv.get("fanout") or not kv.get("results"):
        return err("adjudicate requires --fanout F.json --results R.json.")
    fanout = load_json(kv["fanout"], "fanout")
    results = load_json(kv["results"], "results")
    lanes = fanout.get("lanes", [])
    outs = results.get("results", []) if isinstance(results, dict) else results
    by_lane = {r.get("lane"): r for r in outs if isinstance(r, dict)}

    scored = []
    for lane in lanes:
        n = lane.get("lane")
        r = by_lane.get(n, {})
        status = r.get("status", "missing")
        evidence = r.get("evidence", "")
        if status == "success" and evidence:
            score, verdict = 3, "WIN"
        elif status == "partial" and evidence:
            score, verdict = 2, "CONTINUE"
        elif status == "failure":
            score, verdict = 1, "LOSE"
        else:
            score, verdict = 0, "DISCARD"
        scored.append({"lane": n, "candidate": lane.get("candidate", {}),
                       "status": status, "evidence": evidence, "score": score,
                       "verdict": verdict, "lesson": r.get("lesson", "")})
    scored.sort(key=lambda s: (-s["score"], s["lane"]))
    winner = next((s for s in scored if s["verdict"] == "WIN"), None)
    if winner is None:
        winner = next((s for s in scored if s["verdict"] == "CONTINUE"), None)
    payload = {"ts": now(), "task": fanout.get("task", "?"), "lanes": scored,
               "winner": winner["lane"] if winner else None,
               "action": "adopt-winner" if winner and winner["verdict"] == "WIN"
                         else ("continue-partial" if winner else "abandon-all-with-lessons")}
    if kv.get("out"):
        save_json(kv["out"], payload)
    if kv.get("format") == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for s in scored:
            c = s["candidate"]
            print(f"  lane {s['lane']}: {s['verdict']} ({s['status']}) "
                  f"{c.get('kind', '')} {c.get('id', '')}")
        print(f"[auto-drive] adjudicated: {payload['action']}"
              + (f" (lane {payload['winner']})" if payload["winner"] else ""))
    return 0


def windowed_recs(recs: list, task: str, window: int) -> list:
    """Only trace_done events from the last `window` distinct rounds."""
    rounds = sorted({r.get("round", "-") for r in recs
                     if r.get("task") == task and r.get("event") == "trace_done"})
    if not rounds or window <= 0:
        return [r for r in recs if r.get("task") == task]
    keep = set(rounds[-window:])
    return [r for r in recs if r.get("task") == task and r.get("round", "-") in keep]


def cmd_converge(kv: dict) -> int:
    task = kv.get("task", "")
    if not task:
        return err("converge requires --task T.")
    window = int(kv.get("window", "3"))
    trace_path = Path(kv.get("trace", DEFAULT_TRACE))
    recs = load_traces(trace_path)
    stats = scope_stats(task, windowed_recs(recs, task, window))
    successes = sum(1 for st in stats.values() if st["state"] == "DONE-SUCCESS")
    open_gaps = sum(1 for st in stats.values()
                    if st["state"] in ("FAILED", "PARTIAL", "UNFINISHED", "SKIPPED"))
    if open_gaps == 0 and successes > 0:
        converged, reason = True, f"no open gaps in last {window} round(s) with success on record: move on"
    elif open_gaps == 0:
        converged, reason = True, "no traces at all: park with lesson"
    else:
        converged = False
        reason = (f"{successes} success(es), {open_gaps} open gap(s) "
                  f"in last {window} round(s): keep going")
    payload = {"task": task, "successes": successes, "open_gaps": open_gaps,
               "converged": converged, "reason": reason, "window": window}
    if kv.get("format") == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[auto-drive] converge task '{task}' (window={window}): "
              f"successes={successes} open_gaps={open_gaps}")
        print(f"  → {'CONVERGED: ' + reason if converged else reason}")
    return 0


def run_execute_hook(execute_cmd: str, plan: dict) -> tuple[int, str]:
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                     encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False)
        plan_path = f.name
    try:
        proc = subprocess.run(execute_cmd.split() + [plan_path],
                              capture_output=True, text=True, timeout=3600)
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode, out.strip().splitlines()[-1] if out.strip() else ""
    except subprocess.TimeoutExpired:
        return 124, "execute hook timed out after 3600s"
    finally:
        try:
            Path(plan_path).unlink()
        except OSError:
            pass


def cmd_run(kv: dict) -> int:
    task = kv.get("task", "")
    if not task or not kv.get("tasks"):
        return err("run requires --task T --tasks A.json.")
    trace_path = kv.get("trace", DEFAULT_TRACE)
    round_log = kv.get("round-log", "rounds.jsonl")
    rounds = int(kv.get("rounds", "5"))
    lanes_n = int(kv.get("lanes", "2"))
    window = int(kv.get("window", "3"))
    max_cost = kv.get("max-cost")
    kind = kv.get("kind", "code")
    execute_cmd = kv.get("execute", "")

    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="gpt-run-"))
    for rnd in range(1, rounds + 1):
        ck = {"task": task, "trace": trace_path, "window": str(window)}
        cmd_converge(ck)
        recs = load_traces(Path(trace_path))
        stats = scope_stats(task, recs)
        open_gaps = sum(1 for st in stats.values()
                        if st["state"] in ("FAILED", "PARTIAL", "UNFINISHED", "SKIPPED"))
        successes = sum(1 for st in stats.values() if st["state"] == "DONE-SUCCESS")
        if open_gaps == 0 and (successes > 0 or not stats):
            print(f"[auto-drive] run: converged after {rnd - 1} round(s).")
            return 0
        lk = {"task": task, "trace": trace_path, "out": str(tmp / f"l{rnd}.json")}
        cmd_learn(lk)
        ek = {"task": task, "kind": kind, "trace": trace_path,
              "out": str(tmp / f"e{rnd}.json")}
        cmd_effort(ek)
        ck2 = {"task": task, "tasks": kv["tasks"], "trace": trace_path,
               "learned": str(tmp / f"l{rnd}.json"),
               "out": str(tmp / f"c{rnd}.json")}
        if cmd_candidates(ck2) != 0:
            return 2
        dk = {"candidates": str(tmp / f"c{rnd}.json"),
              "out": str(tmp / f"d{rnd}.json"), "fanout": str(lanes_n)}
        if max_cost:
            dk["max-cost"] = max_cost
        rc = cmd_decide(dk)
        if rc == 3:
            cmd_log_decision({"round-log": round_log,
                              "decision": str(tmp / f"d{rnd}.json")})
            print(f"[auto-drive] run: parked at round {rnd} (no viable candidate).")
            return 3
        if rc != 0:
            return 2
        cmd_log_decision({"round-log": round_log,
                          "decision": str(tmp / f"d{rnd}.json")})
        if not execute_cmd:
            print(f"[auto-drive] run: round {rnd} decided (dry, no --execute hook).")
            return 0
        decision = load_json(str(tmp / f"d{rnd}.json"), "decision")
        lanes = decision.get("lanes", [])
        outs = []
        for i, c in enumerate(lanes, 1):
            plan = {"task": task, "lane": i, "candidate": c,
                    "trace": trace_path, "round_log": round_log,
                    "round": rnd, "kind": kind}
            code, tail = run_execute_hook(execute_cmd, plan)
            outs.append({"lane": i, "status": "success" if code == 0 else "failure",
                         "evidence": tail, "lesson": "" if code == 0 else tail})
        save_json(str(tmp / f"r{rnd}.json"), {"results": outs})
        cmd_fanout({"decision": str(tmp / f"d{rnd}.json"),
                    "lanes": str(len(lanes)), "out": str(tmp / f"f{rnd}.json")})
        cmd_adjudicate({"fanout": str(tmp / f"f{rnd}.json"),
                        "results": str(tmp / f"r{rnd}.json"),
                        "out": str(tmp / f"a{rnd}.json")})
        print(f"[auto-drive] run: round {rnd} executed {len(lanes)} lane(s).")
    print(f"[auto-drive] run: rounds exhausted ({rounds}); task still open.")
    return 0


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in (
            "candidates", "decide", "log-decision", "learn", "effort",
            "fanout", "adjudicate", "converge", "run"):
        print(__doc__)
        return 2
    action = sys.argv[1]
    kv = parse_kv(sys.argv[2:])
    if action == "candidates":
        return cmd_candidates(kv)
    if action == "decide":
        return cmd_decide(kv)
    if action == "log-decision":
        return cmd_log_decision(kv)
    if action == "learn":
        return cmd_learn(kv)
    if action == "effort":
        return cmd_effort(kv)
    if action == "fanout":
        return cmd_fanout(kv)
    if action == "adjudicate":
        return cmd_adjudicate(kv)
    if action == "converge":
        return cmd_converge(kv)
    return cmd_run(kv)


if __name__ == "__main__":
    sys.exit(main())
