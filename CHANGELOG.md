# Changelog

## 0.3.0 — 2026-12-30

- **Interrupted tool calls: honest handoff assertions.** New
  `interrupted` trace event (a tool call cut off mid-flight by a
  stop, crash, or timeout; optional `args`, `text`, and `evidence`)
  and a new `interrupted_handoff` rule type, backed by a `handoff.py`
  module exporting `check_interrupted_handoff`, `HandoffViolation`,
  `is_side_effecting`, and `is_state_check`. Three violations, each
  naming the exact steps and all reported together: a dropped record
  (an `interrupted` event with no matching prior unmatched `call`),
  an unsupported outcome claim (recovery wording asserting the call
  was cancelled, was not executed, or had no effect with no evidence
  in the trace — honest "outcome unknown" and hedged wording such as
  "may not have executed" never flags, checked clause by clause so a
  hedge cannot launder a definitive claim in the next clause), and a
  direct retry of a side-effecting action before any state check
  (a dropped record plus a retry flags both). An interruption
  resolves on evidence: a `result` for the tool, a state-check call,
  or a non-empty `evidence` field. Side-effecting and state-check
  tools are classified by tool-name verbs by default and can be
  replaced with exact `side_effecting_tools` / `state_check_tools`
  lists in the rule. Existing traces and rules are unaffected. Idea
  from "Tell Only What You Know"
  ([arXiv:2612.46686](https://arxiv.org/abs/2612.46686v1)): after an
  interruption the only honest report is outcome unknown, check
  state first. Also added a GitHub Actions CI workflow running
  pytest on Python 3.10–3.12. Honest residuals: the wording check is
  pattern-based (creative paraphrases evade it), and a state-check
  call counts as evidence even before its result is logged.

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
