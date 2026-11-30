# gpt-deep-drive

[中文](README.md) | English

**An Agent Skill that drives GPT-family models into a low-defensiveness, Opus-style expansive-thinking, token-thrifty, cache-friendly operating mode.**

A self-contained [Agent Skill](https://github.com/anthropics/skills) (`SKILL.md` + `references/` + `scripts/`), compatible with skill discovery in ZCode / Claude Code. The templates inside `references/` also work standalone as a prompt-engineering playbook.

## What problem it solves

| Pain point | How this skill fixes it |
|---|---|
| Over-defensiveness (over-refusal / hedging / preachiness / disclaimer walls) | A literal-frozen system prefix (the "trio": anti-hedging imperatives + persistence block + depth acceptance criteria) + a three-tier refusal triage — tone-level and intent-misjudge-level refusals are solvable by prompt, while **classifier-level blocks are handled as incidents** (prompt tweaks are useless there) |
| Expansive thinking falls short of Claude Opus (shallow instant answers, no branch exploration) | A staged workflow (explore → select → execute → CoVe audit) + obstacle-first (step-back) + 3x solutions + self-consistency adjudication — turning "thinking depth" from model discretion into mandated procedure |
| Exploding quota / shallow answers | The effort economics table (low effort tanks proof tasks; high is the sweet spot; max only with eval-proven benefit) + verbosity/effort separation + compaction thresholds |
| Low prompt-cache hit rate | Literal-frozen prefix discipline + variables-at-the-tail + a freeze-sentinel script + 24h cache retention + shared prefixes across parallel candidates |

## Structure

```text
gpt-deep-drive/
├── SKILL.md                      Workflow S1–S7 + checkpoints CP1–CP7 + quick-start example
├── references/
│   ├── anti-defense.md           Low-defense setup, full prefix-trio template, refusal triage
│   ├── expansive-thinking.md     Staged workflow, technique map (ToT / self-consistency / step-back / CoVe), known failure modes
│   ├── independent-thinking-gpt.md  GPT-side independent-thinking protocol (stance layer: anti-sycophancy / anti-anchoring / mandatory elimination reasons)
│   └── token-cache.md            Effort economics, cache prefix discipline, five-step usage diagnostics
└── scripts/
    ├── prefix_freeze.py          Prefix freeze sentinel (SHA256, zero dependencies)
    ├── reason_trace.py           Reasoning archive: start/step/done/skip/report/gaps (what ran, what worked, what is untouched)
    └── auto_drive.py             Auto-research: learn/effort/fanout/adjudicate/converge/run (no-ask loop, exit 3 = park)
```

## Quick start

**Deploy as a skill** (ZCode / Claude Code):

```bash
cp -r gpt-deep-drive ~/.agents/skills/    # or <project>/.agents/skills/
```

**Arm the freeze sentinel after deployment:**

```bash
py -3 -I prefix_freeze.py freeze <your-system-prefix-file>
# Before every batch of API calls:
py -3 -I prefix_freeze.py check  <your-system-prefix-file>
```

(On Linux/macOS, use `python3 -I` instead of `py -3 -I`.)

**Minimal API skeleton** (explicit effort — since GPT-5.1 the API defaults `reasoning.effort` to `none`; omitting it means zero reasoning):

```json
{
  "model": "gpt-5.2",
  "reasoning": { "effort": "high", "context": "all_turns" },
  "max_output_tokens": 32000,
  "instructions": "<frozen prefix trio, byte-identical every call>",
  "input": [
    { "role": "user", "content": "Round 1 (explore): list 3 viable approaches (at least 1 unconventional). For each: core idea / key obstacle / failure mode. No final solution in this round." }
  ]
}
```

Later rounds only swap the tail of `input`; prefix and effort stay untouched — cache hits + reasoning carried across turns.

## Four mechanism facts (the rationale, verified 2026-11-29)

1. **Defensiveness is built in**: OpenAI's own safe-completions methodology admits "a model can appear safer by refusing more requests"; the GPT-5.2 system card self-reports that Thinking-tier refusals dragged down a bio-safety benchmark.
2. **Effort is just a tuning knob** (OpenAI Reasoning Best Practices, verbatim): quality comes mainly from procedure structure, not the dial.
3. **Verbosity and effort are independent parameters**: answer length and thinking depth are dialed separately.
4. **Cache equals prefix**: GPT-6+ adjusts effort/tools without breaking cache; one changed byte of the prefix = full recompute; `reasoning.context=all_turns` (default on GPT-5.6+) carries staged reasoning across turns.

The evidence chain comes from a three-track community survey on 2026-11-29 (openai/codex GitHub issues, community.openai.com, Reddit/HN/Chinese communities) cross-checked against OpenAI official docs; source URLs are embedded per claim inside `references/`.

## Scope and limits

- Only covers "how to drive GPT": Claude/Gemini native usage and domain-specific discipline are out of scope (domain discipline belongs to the caller's domain/host skills); this skill itself is domain-neutral.
- For the **vendor-neutral edition** (works across GPT/Claude/Gemini), see the sibling repo [llm-deep-drive](https://github.com/Kisketch/llm-deep-drive).
- Platform facts have a shelf life: defer to the current OpenAI Model Release Notes for effort-tier semantics (OpenAI once quietly reduced thinking time — see token-cache.md §5).

## License

MIT — see [LICENSE](LICENSE).

## Version history

- **v1.4.0** (2026-11-30): auto-research reinforcement — `auto_drive.py` gains learn (fail counts → value deltas) / fanout (K-lane concurrency) / effort (task-adaptive tiering) / adjudicate (evidence verdicts) / converge (recomputable stop rule) / run (one-command loop driver); S7 and protocol §6 synced; SKILL 1.3.0 → 1.4.0.
- **v1.3.0** (2026-11-30): independent thinking + reasoning archive + auto-research — new GPT-side independent-thinking protocol (stance layer), `reason_trace.py` reasoning archive (six-state coverage), `auto_drive.py` no-ask auto-direction loop (S7); description gains Do-NOT exclusions; workflow S1–S5 → S1–S7, checkpoints CP1–CP5 → CP1–CP7.
- **v1.2.0** (2026-11-29): general-purpose edition — removed math-domain coupling (examples, verifier wording, and ownership of domain discipline are now domain-neutral); usable in any field.
- **v1.1.0** (2026-11-29): optimized against the anthropics/skills conventions, the DAIR.AI technique library (ToT / self-consistency / step-back / CoVe), and LangGPT structured-prompt principles; added the freeze-sentinel script and quick-start example.
- **v1.0.0** (2026-11-29): first release, based on the three-track community survey + official documentation verification.
