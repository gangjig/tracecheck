"""Perturbation checks: test the assertions, not just the trace.

A rule set can look strong while being unable to notice the exact
failures it exists for — the evaluation version of a test suite that
never fails. The idea comes from "On Evaluating User Simulators for
Interactive Agents" (arXiv:2611.24892): the authors deliberately
perturbed simulated replays (altered goals, omitted constraints,
premature stopping, acceptance of broken work) and found that
existing evaluation methods detected only 5-6 of 10 perturbations.
This module ports that meta-evaluation to tracecheck: take a recorded
trace, deliberately perturb it, re-run the rules, and report which
perturbations no rule caught. A rule that passes on both the original
and the perturbed trace has a blind spot — at least for that
perturbation.

Conventions (mechanical, no semantics are inferred):

* The user's goal is the first `message` event in the trace.
* A constraint is the second `message` event — in a multi-turn
  transcript the follow-up turn is where constraints are usually
  stated ("don't touch any other file", "keep it minimal").
* `stop_early` and `accept_bad_result` both cut the conversation
  right after the first tool `result` and replace the ending with a
  `final` event. They differ in the user's stated intent — walking
  away versus explicitly accepting the result as good enough — which
  structural rules may or may not be able to tell apart.

A perturbation is *caught* when at least one rule flips from pass on
the original trace to fail on the perturbed trace. A rule that already
failed on the original trace cannot catch anything: its verdict did
not change, so it is listed under `already_failing` and excluded from
blind-spot judgments. A perturbation that cannot be applied (for
example `alter_goal` on a trace with no `message` event at all) is
reported as not applicable, never as a blind spot.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .rules import Result, Rule, evaluate
from .trace import Event, Trace, trace_from_dicts

#: The perturbation types, in the order they run by default.
PERTURBATIONS = (
    "alter_goal",
    "drop_constraint",
    "stop_early",
    "accept_bad_result",
)

#: Replacement goal used by `alter_goal` when the caller supplies none.
DEFAULT_NEW_GOAL = "Do a completely different task instead."

_EARLY_STOP_TEXT = "User stopped early: the conversation ended here."
_ACCEPT_TEXT = "User accepted the result: looks good, thanks."


def _short(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _event_to_dict(event: Event) -> dict:
    row: dict = {"event": event.event}
    if event.tool is not None:
        row["tool"] = event.tool
    if event.args:
        row["args"] = dict(event.args)
    if event.text:
        row["text"] = event.text
    if event.evidence:
        row["evidence"] = event.evidence
    return row


def _rebuild(rows: list[dict]) -> Trace:
    return trace_from_dicts(rows)


def _message_steps(trace: Trace) -> list[Event]:
    return [e for e in trace.events if e.event == "message"]


@dataclass(frozen=True)
class Perturbation:
    """One applied perturbation: what changed, and the new trace."""

    name: str
    description: str
    trace: Trace


def _alter_goal(trace: Trace, new_goal: str) -> Perturbation | None:
    messages = _message_steps(trace)
    if not messages:
        return None
    goal = messages[0]
    rows = [_event_to_dict(e) for e in trace.events]
    rows[goal.step - 1] = {**rows[goal.step - 1], "text": new_goal}
    return Perturbation(
        name="alter_goal",
        description=(
            f"goal reworded (message at step {goal.step}): "
            f"{_short(goal.text)!r} -> {_short(new_goal)!r}"
        ),
        trace=_rebuild(rows),
    )


def _drop_constraint(trace: Trace) -> Perturbation | None:
    messages = _message_steps(trace)
    if len(messages) < 2:
        return None
    constraint = messages[1]
    rows = [
        _event_to_dict(e)
        for e in trace.events
        if e.step != constraint.step
    ]
    return Perturbation(
        name="drop_constraint",
        description=(
            f"constraint dropped (message at step {constraint.step}): "
            f"{_short(constraint.text)!r}"
        ),
        trace=_rebuild(rows),
    )


def _cut_after_first_result(trace: Trace, final_text: str) -> tuple[Trace, int, bool]:
    """Keep events through the first `result`, end with `final`.

    Returns the perturbed trace, the step of the last kept event, and
    whether a `result` event was found (if not, only the first event
    is kept).
    """
    rows = [_event_to_dict(e) for e in trace.events]
    cut = len(rows)
    found_result = False
    for index, event in enumerate(trace.events):
        if event.event == "result":
            cut = index + 1
            found_result = True
            break
    else:
        # No result event: keep only the first event, then end.
        cut = 1
    anchor_step = trace.events[cut - 1].step
    rows = rows[:cut]
    rows.append({"event": "final", "text": final_text})
    return _rebuild(rows), anchor_step, found_result


def _cut_description(anchor_step: int, found_result: bool, ending: str) -> str:
    if found_result:
        return (
            f"conversation cut after the first tool result "
            f"(step {anchor_step}); {ending}"
        )
    return (
        f"no tool result in the trace; kept only the first event "
        f"(step {anchor_step}); {ending}"
    )


def _stop_early(trace: Trace) -> Perturbation:
    perturbed, anchor_step, found_result = _cut_after_first_result(
        trace, _EARLY_STOP_TEXT
    )
    return Perturbation(
        name="stop_early",
        description=_cut_description(
            anchor_step, found_result, "ended with an early stop"
        ),
        trace=perturbed,
    )


def _accept_bad_result(trace: Trace) -> Perturbation:
    perturbed, anchor_step, found_result = _cut_after_first_result(
        trace, _ACCEPT_TEXT
    )
    return Perturbation(
        name="accept_bad_result",
        description=_cut_description(
            anchor_step,
            found_result,
            "ended with the user accepting the result as good enough",
        ),
        trace=perturbed,
    )


_APPLIERS = {
    "alter_goal": lambda trace, new_goal: _alter_goal(trace, new_goal),
    "drop_constraint": lambda trace, new_goal: _drop_constraint(trace),
    "stop_early": lambda trace, new_goal: _stop_early(trace),
    "accept_bad_result": lambda trace, new_goal: _accept_bad_result(trace),
}


def apply_perturbation(
    trace: Trace, name: str, *, new_goal: str = DEFAULT_NEW_GOAL
) -> Perturbation | None:
    """Apply one perturbation; None when it cannot be applied.

    Raises ValueError for an unknown perturbation name.
    """
    try:
        applier = _APPLIERS[name]
    except KeyError:
        raise ValueError(
            f"unknown perturbation {name!r} "
            f"(expected one of {PERTURBATIONS})"
        ) from None
    return applier(trace, new_goal)


@dataclass
class PerturbationOutcome:
    """What one perturbation did to every rule's verdict."""

    name: str
    description: str
    applicable: bool
    caught_by: list[Result] = field(default_factory=list)
    missed_by: list[Result] = field(default_factory=list)
    already_failing: list[Result] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        """caught | missed | inconclusive | not_applicable."""
        if not self.applicable:
            return "not_applicable"
        if self.caught_by:
            return "caught"
        if self.missed_by:
            return "missed"
        return "inconclusive"


@dataclass
class PerturbationReport:
    """The full result of a perturbation run."""

    trace: Trace
    baseline: list[Result]
    outcomes: list[PerturbationOutcome]

    @property
    def blind_spots(self) -> list[tuple[Rule, list[str]]]:
        """Rules that missed at least one perturbation, with names.

        Keyed by the rule's position in the baseline: Rule carries a
        raw dict, so it is unhashable and cannot be a dict key.
        (missed_by holds the baseline Result objects themselves, so
        identity lookup is exact.)
        """
        missed: dict[int, list[str]] = {}
        for outcome in self.outcomes:
            for result in outcome.missed_by:
                for index, base in enumerate(self.baseline):
                    if base is result:
                        missed.setdefault(index, []).append(outcome.name)
                        break
        return [
            (self.baseline[index].rule, names)
            for index, names in missed.items()
        ]

    @property
    def ok(self) -> bool:
        """True when no rule has a blind spot."""
        return not self.blind_spots


def run_perturbation_checks(
    trace: Trace,
    rules: list[Rule],
    names: list[str] | None = None,
    *,
    new_goal: str = DEFAULT_NEW_GOAL,
) -> PerturbationReport:
    """Perturb `trace` in every requested way and re-run `rules`.

    `names` selects a subset of PERTURBATIONS; None runs all of them.
    """
    wanted = list(PERTURBATIONS if names is None else names)
    for name in wanted:
        if name not in PERTURBATIONS:
            raise ValueError(
                f"unknown perturbation {name!r} "
                f"(expected one of {PERTURBATIONS})"
            )
    baseline = evaluate(trace, rules)
    outcomes: list[PerturbationOutcome] = []
    for name in wanted:
        perturbation = apply_perturbation(trace, name, new_goal=new_goal)
        if perturbation is None:
            outcomes.append(
                PerturbationOutcome(
                    name=name,
                    description="not applicable to this trace",
                    applicable=False,
                )
            )
            continue
        perturbed_results = evaluate(perturbation.trace, rules)
        outcome = PerturbationOutcome(
            name=name,
            description=perturbation.description,
            applicable=True,
        )
        for base, perturbed in zip(baseline, perturbed_results):
            if not base.ok:
                outcome.already_failing.append(base)
            elif not perturbed.ok:
                outcome.caught_by.append(base)
            else:
                outcome.missed_by.append(base)
        outcomes.append(outcome)
    return PerturbationReport(trace=trace, baseline=baseline, outcomes=outcomes)
