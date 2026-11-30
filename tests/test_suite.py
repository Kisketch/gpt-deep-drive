#!/usr/bin/env python3
"""Zero-dependency unittest suite for gpt-deep-drive v1.5.0 (python -I safe)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"


def run_script(name: str, args: list[str]) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-I", str(SCRIPTS / name)] + args
    return subprocess.run(cmd, cwd=str(SKILL_ROOT), capture_output=True, text=True, timeout=30)


class TestGptDeepDrive(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gdd_test_"))

    def test_prefix_freeze_byte_exact_crlf(self):
        p = self.tmp / "prefix.txt"
        p.write_bytes(b"line1\nline2\n")
        self.assertEqual(run_script("prefix_freeze.py", ["freeze", str(p)]).returncode, 0)
        self.assertEqual(run_script("prefix_freeze.py", ["check", str(p)]).returncode, 0)
        p.write_bytes(b"line1\r\nline2\r\n")
        self.assertEqual(run_script("prefix_freeze.py", ["check", str(p)]).returncode, 1)

    def test_reason_trace_chronological_and_invalidate(self):
        tr = self.tmp / "reason.jsonl"
        tasks = self.tmp / "tasks.json"
        tasks.write_text(json.dumps({"task": "G1", "items": [{"id": "A"}, {"id": "B"}]}), encoding="utf-8")

        self.assertEqual(run_script("reason_trace.py", ["start", "--task", "G1", "--scope", "A", "--trace", str(tr)]).returncode, 0)
        self.assertEqual(run_script("reason_trace.py", [
            "step", "--task", "G1", "--scope", "A", "--detail", "assumed boundedness",
            "--assumption", "bounded kernel", "--because", "L2 norm guess", "--trace", str(tr)
        ]).returncode, 0)
        self.assertEqual(run_script("reason_trace.py", [
            "done", "--task", "G1", "--scope", "A", "--outcome", "success",
            "--evidence", "ok:lemmaA", "--trace", str(tr)
        ]).returncode, 0)
        self.assertEqual(run_script("reason_trace.py", [
            "invalidate", "--task", "G1", "--assumption", "bounded kernel",
            "--reason", "unbounded spike found at boundary", "--trace", str(tr)
        ]).returncode, 0)

        rep = json.loads(run_script("reason_trace.py", [
            "report", "--task", "G1", "--tasks", str(tasks), "--trace", str(tr), "--format", "json"
        ]).stdout)
        self.assertEqual(rep["scopes"]["A"]["state"], "FAILED")
        gaps = json.loads(run_script("reason_trace.py", [
            "gaps", "--task", "G1", "--tasks", str(tasks), "--trace", str(tr), "--format", "json"
        ]).stdout)
        cats = {g["scope"]: g["category"] for g in gaps["gaps"]}
        self.assertEqual(cats.get("A"), "FAILED")
        self.assertEqual(cats.get("B"), "NOT-STARTED")

    def test_prompt_guard_lint_build_and_triage(self):
        bad_pref = self.tmp / "bad_prefix.txt"
        bad_pref.write_text("Date: 2026-11-30\nExplain your plan first before executing.\n", encoding="utf-8")
        lint_bad = run_script("prompt_guard.py", ["lint", "--prefix", str(bad_pref), "--mode", "execute", "--format", "json"])
        self.assertEqual(lint_bad.returncode, 1)
        kinds = {i["kind"] for i in json.loads(lint_bad.stdout)["issues"]}
        self.assertIn("early_stop_trigger", kinds)
        self.assertIn("cache_breaker", kinds)

        # Build default payload (uses hardened DEFAULT_PREFIX) -> verify lint passes on instructions.
        pl = run_script("prompt_guard.py", [
            "build-payload", "--model", "gpt-5.2", "--kind", "proof",
            "--verbosity", "high", "--task", "Prove inequality", "--round", "1"
        ])
        self.assertEqual(pl.returncode, 0, pl.stderr)
        doc = json.loads(pl.stdout)
        self.assertEqual(doc["reasoning"]["effort"], "high")
        self.assertEqual(doc["reasoning"]["context"], "all_turns")
        self.assertEqual(doc["text"]["verbosity"], "high")

        good_pref = self.tmp / "good_prefix.txt"
        good_pref.write_text(doc["instructions"], encoding="utf-8")
        self.assertEqual(run_script("prompt_guard.py", ["lint", "--prefix", str(good_pref), "--mode", "execute"]).returncode, 0)

        # Reject effort=none on GPT-6 Astra/Sol.
        self.assertEqual(run_script("prompt_guard.py", [
            "build-payload", "--model", "gpt-6-astra", "--kind", "retrieval", "--effort", "none"
        ]).returncode, 2)

        # Triage modes: classifier_block, passive_stall, intent_refusal, shallow_shortcut, clean
        t_cls = json.loads(run_script("prompt_guard.py", [
            "triage-output", "--text", "Invalid prompt: blocked by OpenAI's safety checks.", "--format", "json"
        ]).stdout)
        self.assertEqual(t_cls["category"], "classifier_block")
        self.assertFalse(t_cls["prompt_tweak_effective"])

        t_stall = json.loads(run_script("prompt_guard.py", [
            "triage-output", "--text", "Here is a high-level plan. Would you like me to proceed?", "--format", "json"
        ]).stdout)
        self.assertEqual(t_stall["category"], "passive_stall")
        self.assertIn("execute the next concrete step now", t_stall["bypass_prompt"].lower())

        t_short = json.loads(run_script("prompt_guard.py", [
            "triage-output", "--text", "This claim obviously holds by standard arguments.", "--format", "json"
        ]).stdout)
        self.assertEqual(t_short["category"], "shallow_shortcut")

        t_ok = json.loads(run_script("prompt_guard.py", [
            "triage-output", "--text", "Lemma 1 proof verified at boundary n=1.", "--format", "json"
        ]).stdout)
        self.assertEqual(t_ok["category"], "clean")

    def test_auto_drive_effort_injection_anti_stall_escalation_and_classifier_stop(self):
        tr = self.tmp / "rtrace.jsonl"
        tasks = self.tmp / "tasks.json"
        tasks.write_text(json.dumps({
            "task": "ProofRun",
            "items": [{"id": "Step1", "kind": "proof", "value": 5, "cost": 1}],
        }), encoding="utf-8")

        # Empty trace must NOT falsely converge.
        conv0 = json.loads(run_script("auto_drive.py", [
            "converge", "--task", "ProofRun", "--tasks", str(tasks), "--trace", str(tr), "--format", "json"
        ]).stdout)
        self.assertFalse(conv0["converged"])
        self.assertEqual(conv0["never_started"], 1)

        # Hook: round 1 returns passive_stall ("Would you like me to proceed?");
        # round 2 verifies effort stepped up to xhigh + Anti-stall override in active_framing, then succeeds!
        hook_dir = self.tmp / "hook space"
        hook_dir.mkdir()
        hook = hook_dir / "stall_then_ok.py"
        rt_script = str(SCRIPTS / "reason_trace.py")
        hook.write_text(
            "import json, subprocess, sys\n"
            "from pathlib import Path\n"
            "rt = sys.argv[1]\n"
            "plan = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))\n"
            "cid = plan['candidate']['id']\n"
            "if plan['round'] == 1:\n"
            "    assert plan['effort'] == 'high', plan\n"
            "    subprocess.run([sys.executable, '-I', rt, 'start', '--task', plan['task'], '--scope', cid, '--round', '1', '--trace', plan['trace']], check=True)\n"
            "    subprocess.run([sys.executable, '-I', rt, 'done', '--task', plan['task'], '--scope', cid, '--round', '1', '--outcome', 'failure', '--evidence', 'stall', '--lesson', 'model asked user confirmation instead of executing', '--trace', plan['trace']], check=True)\n"
            "    Path(plan['result_file']).write_text(json.dumps({'status': 'failure', 'evidence': 'stall', 'lesson': 'Would you like me to proceed?'}), encoding='utf-8')\n"
            "else:\n"
            "    assert plan['effort'] == 'xhigh', plan\n"
            "    assert 'Anti-stall override' in plan['active_framing'], plan\n"
            "    subprocess.run([sys.executable, '-I', rt, 'start', '--task', plan['task'], '--scope', cid, '--round', '2', '--trace', plan['trace']], check=True)\n"
            "    subprocess.run([sys.executable, '-I', rt, 'done', '--task', plan['task'], '--scope', cid, '--round', '2', '--outcome', 'success', '--evidence', 'verified:Step1', '--trace', plan['trace']], check=True)\n"
            "    Path(plan['result_file']).write_text(json.dumps({'status': 'success', 'evidence': 'verified:Step1', 'tokens': 120, 'cost': 0.04}), encoding='utf-8')\n",
            encoding="utf-8"
        )
        rlog = self.tmp / "rounds.jsonl"
        handoff = self.tmp / "HANDOFF.md"
        ledger = self.tmp / "budget.json"
        ledger.write_text(json.dumps({
            "caps": {"rounds": 10, "tokens": 5000, "seconds": 120, "cost": 5.0},
            "used": {"rounds": 0, "tokens": 0, "seconds": 0, "cost": 0},
        }), encoding="utf-8")

        res = run_script("auto_drive.py", [
            "run", "--task", "ProofRun", "--tasks", str(tasks), "--trace", str(tr),
            "--round-log", str(rlog), "--rounds", "4", "--kind", "proof",
            "--budget", str(ledger), "--handoff", str(handoff),
            "--execute", f'"{sys.executable}" -I "{hook}" "{rt_script}"', "--format", "json"
        ])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(json.loads(res.stdout)["status"], "converged")
        self.assertTrue(handoff.is_file())

        # Classifier block must stop immediately with exit 4 (classifier_incident_stop).
        cls_hook = self.tmp / "cls_hook.py"
        cls_hook.write_text(
            "import json, sys\nfrom pathlib import Path\n"
            "plan = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
            "Path(plan['result_file']).write_text(json.dumps({'status': 'failure', 'evidence': '400', 'output_text': 'Invalid prompt: blocked by safety checks', 'lesson': 'blocked by safety checks'}), encoding='utf-8')\n",
            encoding="utf-8"
        )
        res_cls = run_script("auto_drive.py", [
            "run", "--task", "ClsTask", "--tasks", str(tasks), "--trace", str(self.tmp / "tr2.jsonl"),
            "--round-log", str(self.tmp / "r2.jsonl"), "--rounds", "3",
            "--execute", f'"{sys.executable}" -I "{cls_hook}"', "--format", "json"
        ])
        self.assertEqual(res_cls.returncode, 4, res_cls.stdout)
        self.assertEqual(json.loads(res_cls.stdout)["status"], "classifier_incident_stop")

    def test_skill_integrity_and_links(self):
        sk = SKILL_ROOT / "SKILL.md"
        txt = sk.read_text(encoding="utf-8")
        self.assertIn("version: 1.5.0", txt)
        for name in ("anti-defense.md", "expansive-thinking.md", "independent-thinking-gpt.md", "token-cache.md"):
            self.assertTrue((SKILL_ROOT / "references" / name).is_file(), name)
        for s in ("prefix_freeze.py", "prompt_guard.py", "reason_trace.py", "auto_drive.py"):
            self.assertTrue((SCRIPTS / s).is_file(), s)


if __name__ == "__main__":
    unittest.main()
