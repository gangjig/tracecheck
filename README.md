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
optional `args`), `message`, and `final`. This is the least common
denominator of agent logging — any harness that can log what it did
can emit it, and tracecheck never needs to know which framework
produced the run.

## Rules

A rules file is a JSON list. Seven rule types cover the failure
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

Semantics are documented per rule in the module and are strict about
vacuous cases: `order` passes if the `after` tool is never called,
and `requires` passes if its target never occurs — a rule constrains
what happens *when* the agent acts, and `min_calls` is the tool for
forcing an action to happen at all.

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
> order (tool calls and their results, messages, and a final event),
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
> exit-code contract (0 no blind spots, 1 blind spot found).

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
- **`stop_early` and `accept_bad_result` differ in stated intent,
  not structure.** Both cut the trace at the same point and end it
  with a `final` event; a rule set that only inspects calls and
  counts will treat them identically, which is itself a finding
  about what the rules can see.

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e . pytest
python -m pytest        # 30 tests, fully offline
```

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Gang Ji.
