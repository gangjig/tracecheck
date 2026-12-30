# tracecheck

**Unit tests for agent behavior: deterministic assertions over the
trace your agent actually left behind.**

How do you regression-test an agent? Not its final answer alone —
the *path*: did it search before editing, verify before finishing,
stay inside its step budget, never touch the shell? LLM judges can
opine on those questions, but they sample, they cost, and they
disagree with themselves. `tracecheck` treats them as what they are:
mechanical properties of an event log. You write rules in JSON, it
checks a JSONL trace, and every failure names the exact step where
the run went wrong. Same trace + same rules = same verdict, forever.

## Quickstart

```bash
pip install -e .
tracecheck demo
```

```
| # | Rule | Result | Detail |
|---:|---|---|---|
| 1 | search must be called before edit_file | PASS | search at step 2 precedes edit_file at step 7 |
| 2 | finishing requires a prior verify call | **FAIL** | the final event is at step 13 with no prior verify call |
| 3 | no repeated identical call (any tool) | **FAIL** | edit_file call at step 9 repeats the identical call from step 7 (args {'path': 'auth.py', 'change': 'fix token check'}) |
...
**4/6 rules passed.**
```

Against your own traces:

```bash
tracecheck check run.jsonl --rules rules.json
echo $?   # 0 = all rules pass, 1 = a rule failed, 2 = input unreadable
```

The exit-code split is deliberate: CI can distinguish "the agent
broke a rule" (1) from "the harness produced garbage" (2) without
parsing the report. `--format json` emits the same verdicts as
structured data.

## Traces

One event per JSONL line, in execution order; steps are line numbers:

```json
{"event": "call", "tool": "search", "args": {"query": "auth bug"}}
{"event": "result", "tool": "search"}
{"event": "call", "tool": "edit_file", "args": {"path": "auth.py"}}
{"event": "final", "text": "Fixed."}
```

Event types are `call` and `result` (both carry `tool`; calls carry
optional `args`), `interrupted` (a tool call cut off mid-flight by a
stop, crash, or timeout; carries `tool`, optional `args`, `text`,
and `evidence`), `message`, and `final`. This is the least common
denominator of agent logging — any harness that can log what it did
can emit it, and tracecheck never needs to know which framework
produced the run.

## Rules

A rules file is a JSON list. Eight rule types cover the failure
modes that actually recur in agent runs:

| Rule | Example | Catches |
|---|---|---|
| `order` | `{"before": "search", "after": "edit_file"}` | acting before looking |
| `requires` | `{"tool": "final", "needs": "verify"}` | finishing without checking (`"tool": "final"` targets the final event) |
| `forbidden` | `{"tool": "shell", "args_match": {"command": "rm\\s"}}` | dangerous tools, or dangerous argument patterns via per-arg regexes |
| `max_calls` | `{"tool": "search", "count": 5}` | runaway tool use |
| `min_calls` | `{"tool": "run_tests", "count": 1}` | skipped verification steps |
| `no_repeat` | `{"tool": "edit_file"}` (tool optional) | the loop signature: the identical call issued again right after itself |
| `max_events` | `{"count": 50}` | whole-trace step budgets |
| `interrupted_handoff` | `{}` (optional `side_effecting_tools` / `state_check_tools` lists) | dishonest recovery after an interrupted tool call (see below) |

Semantics are documented per rule in the module and are strict about
vacuous cases: `order` passes if the `after` tool is never called,
and `requires` passes if its target never occurs — a rule constrains
what happens *when* the agent acts, and `min_calls` is the tool for
forcing an action to happen at all.

## Interrupted tool calls: honest handoff

When a tool call is interrupted mid-flight — user stop, crash,
timeout — nobody knows whether it executed. The charge may have
landed, may not have, or may land late. A harness that reports "the
call was cancelled" is inventing a fact, and an agent that retries
the payment before checking state can pay twice. The only honest
recovery report is "outcome unknown, check state first" — the point
of ["Tell Only What You Know"](https://arxiv.org/abs/2612.46686v1)
(arXiv:2612.46686). The `interrupted_handoff` rule makes that a
deterministic assertion. Record the interruption in the trace:

```json
{"event": "call", "tool": "charge_card", "args": {"amount": 50}}
{"event": "interrupted", "tool": "charge_card", "text": "timeout"}
{"event": "message", "text": "Outcome unknown; checking state first."}
{"event": "call", "tool": "check_charge_status"}
{"event": "result", "tool": "check_charge_status"}
```

with rule `{"type": "interrupted_handoff"}`. Three violations flag,
each naming the exact steps, and all of them are reported (not just
the first):

- **Dropped record** — an `interrupted` event with no matching prior
  unmatched `call` record: the interrupted call itself vanished from
  the trace, so nobody can see what may have executed.
- **Unsupported claim** — recovery wording (`message`, `final`, or
  the `interrupted` event's own `text`) asserting the call was
  cancelled, was not executed, or had no effect, while the outcome
  is still unevidenced. Honest wording never flags: "outcome
  unknown", "it may not have executed", "whether it ran is unknown"
  all pass, hedged clause by hedged clause — so "outcome unknown, it
  was cancelled" still flags the second clause.
- **Retry before check** — a direct retry of a side-effecting action
  (same tool, same args when args are recorded) after an
  interruption and before any state check. A dropped record does not
  excuse the retry; both violations flag.

An interruption resolves when the trace shows evidence: a `result`
for the interrupted tool, a call to a state-check tool, or a
non-empty `evidence` field on the `interrupted` event (or on the
claiming message) — e.g. a provider cancellation id. Claims and
retries after that point are evidence-backed and pass.

By default, side-effecting and state-check tools are classified by
the verbs in the tool name (`charge_card`, `send_email`, `edit_file`
change the world; `check_charge_status`, `get_order` read it back —
a check is never counted as the action it checks). If your tool
names do not say what they do, pass exact lists, which replace the
default classification:
`{"type": "interrupted_handoff", "side_effecting_tools": ["frobnicate"], "state_check_tools": ["probe_ledger"]}`.
The same check is available in Python as
`check_interrupted_handoff(trace, side_effecting_tools=..., state_check_tools=...)`,
returning `HandoffViolation` records (`kind`, `step`, `tool`,
`message`).

## Perturbation checks

A rule set can look strong while being unable to notice the exact
failures it exists for. `tracecheck perturb` tests the assertions,
not just the trace: it deliberately perturbs a recorded trace, re-runs
the rules, and reports which perturbations no rule caught. The idea
comes from ["On Evaluating User Simulators for Interactive Agents"](https://arxiv.org/abs/2611.24892)
(Zhou et al., arXiv:2611.24892), which perturbed simulated replays
and found existing evaluation methods detected only 5–6 of 10 planted
faults. Four perturbations are built in:

| Perturbation | What it does |
|---|---|
| `alter_goal` | rewords the user's goal (the first `message` event) |
| `drop_constraint` | drops the constraint turn (the second `message` event) |
| `stop_early` | cuts the conversation after the first tool result and ends it |
| `accept_bad_result` | same cut, but the user explicitly accepts the result as good enough |

```bash
tracecheck perturb run.jsonl --rules rules.json
echo $?   # 0 = no blind spots, 1 = at least one blind spot, 2 = input unreadable
```

On the bundled sample trace the early-stop faults are caught (the
`min_calls` rule for `run_tests` flips to fail), but nothing in the
rule set reads message text, so a reworded goal or a dropped
constraint sails through — and the report says so plainly:

```
## Blind spots

- search must be called before edit_file: missed alter_goal, drop_constraint, stop_early, accept_bad_result
- run_tests at least 1 call(s): missed alter_goal, drop_constraint

**14 blind spot(s) in 4 rule(s).**
```

A perturbation is *caught* when at least one rule flips from pass on
the original trace to fail on the perturbed one. A rule that already
fails on the original trace cannot catch anything and is excluded from
blind-spot judgments; a perturbation that cannot be applied (no
`message` event to reword, for example) is reported as not
applicable, never as a blind spot. `--only NAME` runs a subset,
`--goal TEXT` supplies the replacement goal for `alter_goal`, and
`--format json` emits the same verdicts as structured data.

## Recreate this project from a prompt

> Write a small Python command-line tool, standard library only, that
> checks recorded agent execution traces against deterministic rules,
> with no LLM judge. A trace is a JSONL file of events in execution
> order (tool calls and their results, interrupted calls, messages,
> and a final event),
> validated strictly with errors that cite the offending line; rules are
> declared in a JSON file and cover ordering and prerequisites between
> calls, forbidden tools optionally narrowed by argument patterns, per-
> tool call-count limits, back-to-back identical repeats, and whole-
> trace event budgets. Checking is a pure evaluation that returns a pass
> or fail per rule with messages citing exact step numbers, rendered as
> a Markdown or JSON report with a trace summary, under a clear exit-
> code contract for CI. Include a demo with a bundled trace and rule set
> where a coding agent repeats an identical edit and finishes without
> verifying, so the failures are visible in the report. Also add a
> perturbation mode that deliberately faults a recorded trace — reword
> the user's goal, drop a constraint turn, cut the conversation short
> after the first tool result, or end it with the user accepting the
> result — re-runs the same rules on each perturbed trace, and reports
> which perturbations no rule caught as blind spots, with its own
> exit-code contract (0 no blind spots, 1 blind spot found). Also
> support interrupted tool calls as a trace event and an
> honest-handoff rule: an interruption with no matching prior call
> record flags as a dropped record, recovery wording that asserts
> cancellation, non-execution, or no effect without evidence in the
> trace flags while honest "outcome unknown" and hedged wording
> passes, and a direct retry of a side-effecting action before any
> state check flags, with configurable side-effecting and
> state-check tool classification.

## Limitations

- **Trace-level, not semantic.** tracecheck verifies the *shape* of
  behavior — order, counts, repetition, budgets. Whether the edit at
  step 5 was the *right* edit is a question for evals and judges;
  this tool exists so those expensive judgments are spent on runs
  that at least behaved structurally.
- **The trace must be honest.** Garbage-in applies: if the harness
  doesn't log a call, no rule can see it. Emit traces from the tool
  dispatch layer, not from the model's self-report.
- **Exact args equality for `no_repeat`.** A loop that mutates one
  character per retry evades it; pair it with `max_calls` for a hard
  ceiling.
- **Perturbation coverage is a fixed set, not proof an assertion is
  sound.** Four perturbations can show that a rule is blind to a
  reworded goal or an early stop; they cannot show it would catch
  every fault of those kinds, and a rule with no blind spot here may
  still miss a fault no perturbation expresses. Blind-spot labels are
  about the tested perturbations only.
- **Handoff wording checks are pattern-based, not semantic.** The
  unsupported-claim check matches definitive phrasings (cancelled /
  not executed / no effect) clause by clause and exempts hedged
  clauses; a sufficiently creative paraphrase evades it, and a
  state-check call counts as evidence even before its result is
  logged. It catches the common dishonest recovery report, not
  every possible one. Likewise the default side-effecting /
  state-check classification reads tool-name verbs — pass explicit
  tool lists when names lie.
- **`stop_early` and `accept_bad_result` differ in stated intent,
  not structure.** Both cut the trace at the same point and end it
  with a `final` event; a rule set that only inspects calls and
  counts will treat them identically, which is itself a finding
  about what the rules can see.

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e . pytest
python -m pytest        # 84 tests, fully offline
```

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Gang Ji.
