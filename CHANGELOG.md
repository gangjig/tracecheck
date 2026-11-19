# Changelog

## 0.2.0 — 2026-11-19

- **Perturbation checks: test the assertions, not just the trace.**
  New `tracecheck perturb` subcommand (and `perturb.py` module) that
  deliberately faults a recorded trace — `alter_goal` (rewords the
  first `message` event), `drop_constraint` (drops the second
  `message` event), `stop_early` (cuts after the first tool result),
  `accept_bad_result` (same cut, user accepts the result) — re-runs
  the rules on each perturbed trace, and reports which perturbations
  no rule caught as blind spots, in Markdown or JSON. A rule that
  already fails on the original trace is excluded from blind-spot
  judgments; a perturbation that cannot be applied is reported as not
  applicable. Exit codes 0 / 1 / 2 for no blind spots / blind spot /
  unreadable input; `--only` selects perturbations, `--goal` supplies
  the replacement goal. The bundled sample trace gained a goal and a
  constraint message so all four perturbations run on the demo data;
  the demo check itself still shows 4/6 rules passed. Idea from "On
  Evaluating User Simulators for Interactive Agents"
  (arXiv:2611.24892), which found existing evaluation methods detect
  only 5–6 of 10 planted faults. Honest residuals: four fixed
  perturbations are not proof an assertion is sound, and `stop_early`
  vs `accept_bad_result` differ in stated intent, not structure.

## 0.1.0 — 2026-10-31

- **Initial release: deterministic assertions over agent traces.**
  Traces are JSONL event logs (`call` / `result` / `message` /
  `final`, steps numbered by line) with strict, line-cited
  validation. Rules are a JSON list of seven types — `order`,
  `requires` (including `"tool": "final"` for finish-line
  requirements), `forbidden` (with optional per-argument regex
  narrowing), `max_calls`, `min_calls`, `no_repeat` (the identical
  back-to-back call, the agent-loop signature), and `max_events` —
  each with documented vacuous-pass semantics and failure messages
  that name the exact step. Reports render as Markdown or JSON with
  a trace summary. The `check` subcommand exits 0 / 1 / 2 for
  pass / rule failure / unreadable input, so CI can tell a
  misbehaving agent from a broken harness; `demo` checks a bundled
  coding-agent trace that repeats an edit and finishes without
  verifying (4 of 6 rules pass). Standard library only.
