"""Perturbation checks: each fault type, blind-spot reporting, CLI."""

import json

import pytest

from tracecheck.cli import main
from tracecheck.perturb import (
    PERTURBATIONS,
    apply_perturbation,
    run_perturbation_checks,
)
from tracecheck.report import (
    perturbation_report_to_dict,
    render_perturbation_json,
    render_perturbation_markdown,
)
from tracecheck.rules import Rule, load_rules
from tracecheck.trace import trace_from_dicts

TRACE = [
    {"event": "message", "text": "Fix the auth bug."},
    {"event": "call", "tool": "search", "args": {"query": "auth bug"}},
    {"event": "result", "tool": "search"},
    {"event": "message", "text": "Don't touch any other file."},
    {"event": "call", "tool": "edit_file", "args": {"path": "auth.py"}},
    {"event": "result", "tool": "edit_file"},
    {"event": "call", "tool": "verify", "args": {}},
    {"event": "result", "tool": "verify"},
    {"event": "final", "text": "Fixed."},
]

RULES = [
    {"type": "requires", "tool": "final", "needs": "verify"},
    {"type": "min_calls", "tool": "verify", "count": 1},
    {"type": "max_calls", "tool": "search", "count": 5},
]


def rules():
    return [Rule.from_dict(r) for r in RULES]


def trace(rows=None):
    return trace_from_dicts(rows if rows is not None else TRACE)


def test_alter_goal_rewords_first_message_only():
    perturbed = apply_perturbation(trace(), "alter_goal")
    assert perturbed is not None
    assert perturbed.name == "alter_goal"
    texts = [e.text for e in perturbed.trace.events if e.event == "message"]
    assert texts[0] == "Do a completely different task instead."
    assert texts[1] == "Don't touch any other file."
    assert len(perturbed.trace.events) == len(TRACE)
    # A caller-supplied goal is used verbatim.
    custom = apply_perturbation(trace(), "alter_goal", new_goal="Write a poem.")
    assert custom.trace.events[0].text == "Write a poem."


def test_alter_goal_not_applicable_without_messages():
    rows = [
        {"event": "call", "tool": "search", "args": {}},
        {"event": "final", "text": "done"},
    ]
    assert apply_perturbation(trace(rows), "alter_goal") is None


def test_drop_constraint_removes_second_message_and_renumbers():
    perturbed = apply_perturbation(trace(), "drop_constraint")
    assert perturbed is not None
    messages = [e for e in perturbed.trace.events if e.event == "message"]
    assert len(messages) == 1
    assert messages[0].text == "Fix the auth bug."
    assert [e.step for e in perturbed.trace.events] == list(
        range(1, len(TRACE))
    )
    # The edit call moves from step 5 to step 4.
    assert perturbed.trace.calls_to("edit_file")[0].step == 4


def test_drop_constraint_not_applicable_with_fewer_than_two_messages():
    rows = TRACE[:3]  # one message only
    assert apply_perturbation(trace(rows), "drop_constraint") is None


def test_stop_early_cuts_after_first_result():
    perturbed = apply_perturbation(trace(), "stop_early")
    assert perturbed is not None
    events = perturbed.trace.events
    assert len(events) == 4  # goal, search call, search result, final
    assert events[-1].event == "final"
    assert "stopped early" in events[-1].text
    assert perturbed.trace.calls_to("verify") == []


def test_stop_early_without_any_result_keeps_first_event_only():
    rows = [
        {"event": "call", "tool": "search", "args": {}},
        {"event": "call", "tool": "edit_file", "args": {}},
        {"event": "final", "text": "done"},
    ]
    perturbed = apply_perturbation(trace(rows), "stop_early")
    assert len(perturbed.trace.events) == 2
    assert perturbed.trace.events[0].tool == "search"
    assert perturbed.trace.events[1].event == "final"


def test_accept_bad_result_cuts_and_accepts():
    perturbed = apply_perturbation(trace(), "accept_bad_result")
    assert perturbed is not None
    events = perturbed.trace.events
    assert len(events) == 4
    assert events[-1].event == "final"
    assert "accepted" in events[-1].text
    # Same cut point as stop_early, different stated intent.
    early = apply_perturbation(trace(), "stop_early")
    assert [e.event for e in early.trace.events] == [
        e.event for e in events
    ]
    assert early.trace.events[-1].text != events[-1].text


def test_unknown_perturbation_name_rejected():
    with pytest.raises(ValueError, match="unknown perturbation"):
        apply_perturbation(trace(), "teleport")
    with pytest.raises(ValueError, match="unknown perturbation"):
        run_perturbation_checks(trace(), rules(), ["teleport"])


def test_detection_requires_rule_catches_early_stop_and_acceptance():
    report = run_perturbation_checks(trace(), rules())
    by_name = {o.name: o for o in report.outcomes}
    assert [o.name for o in report.outcomes] == list(PERTURBATIONS)
    for name in ("stop_early", "accept_bad_result"):
        outcome = by_name[name]
        assert outcome.verdict == "caught"
        caught = [r.rule.describe() for r in outcome.caught_by]
        assert "finishing requires a prior verify call" in caught
        assert "verify at least 1 call(s)" in caught
        assert [r.rule.describe() for r in outcome.missed_by] == [
            "search at most 5 call(s)"
        ]


def test_text_only_perturbations_are_missed_and_become_blind_spots():
    # No rule inspects message text, so a reworded goal or a dropped
    # constraint changes no verdict: every eligible rule misses.
    report = run_perturbation_checks(trace(), rules())
    by_name = {o.name: o for o in report.outcomes}
    for name in ("alter_goal", "drop_constraint"):
        assert by_name[name].verdict == "missed"
        assert len(by_name[name].missed_by) == 3
    assert not report.ok
    blind = {rule.describe(): names for rule, names in report.blind_spots}
    assert blind["finishing requires a prior verify call"] == [
        "alter_goal",
        "drop_constraint",
    ]
    assert blind["search at most 5 call(s)"] == list(PERTURBATIONS)


def test_already_failing_rules_are_excluded_not_blamed():
    failing = [Rule.from_dict({"type": "forbidden", "tool": "search"})]
    report = run_perturbation_checks(trace(), failing)
    assert report.ok  # a rule failing on the baseline proves nothing
    for outcome in report.outcomes:
        assert outcome.verdict == "inconclusive"
        assert len(outcome.already_failing) == 1
        assert not outcome.caught_by and not outcome.missed_by


def test_not_applicable_outcomes_are_not_blind_spots():
    rows = [
        {"event": "call", "tool": "search", "args": {}},
        {"event": "result", "tool": "search"},
        {"event": "call", "tool": "verify", "args": {}},
        {"event": "final", "text": "done"},
    ]
    report = run_perturbation_checks(trace(rows), rules())
    by_name = {o.name: o for o in report.outcomes}
    assert by_name["alter_goal"].verdict == "not_applicable"
    assert by_name["drop_constraint"].verdict == "not_applicable"
    assert by_name["stop_early"].verdict == "caught"
    # The skipped perturbations create no blind spots, but max_calls
    # still misses the two applicable ones.
    assert not report.ok
    assert report.blind_spots == [
        (rules()[2], ["stop_early", "accept_bad_result"])
    ]


def test_report_dict_and_markdown():
    report = run_perturbation_checks(trace(), rules())
    data = perturbation_report_to_dict(report)
    assert data["metric"] == "tracecheck-perturb"
    assert data["baseline"]["passed"] == 3
    assert data["ok"] is False
    assert data["blind_spot_count"] == 8
    alter = next(p for p in data["perturbations"] if p["name"] == "alter_goal")
    assert alter["verdict"] == "missed"
    assert alter["missed_by"] == [
        "finishing requires a prior verify call",
        "verify at least 1 call(s)",
        "search at most 5 call(s)",
    ]
    md = render_perturbation_markdown(report)
    assert "# Perturbation check" in md
    assert "## Blind spots" in md
    assert "8 blind spot(s) in 3 rule(s)" in md
    assert json.loads(render_perturbation_json(report))["ok"] is False

    clean = run_perturbation_checks(
        trace(), rules(), ["stop_early", "accept_bad_result"]
    )
    # Only the two caught perturbations run: the max_calls rule still
    # misses both, so blind spots remain — narrow it to the rules
    # that can catch.
    assert not clean.ok
    catching_only = run_perturbation_checks(
        trace(), rules()[:2], ["stop_early", "accept_bad_result"]
    )
    assert catching_only.ok
    assert "No blind spots" in render_perturbation_markdown(catching_only)


def _write(tmp_path, rows, rule_dicts):
    trace_path = tmp_path / "t.jsonl"
    trace_path.write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    rules_path = tmp_path / "r.json"
    rules_path.write_text(json.dumps(rule_dicts), encoding="utf-8")
    return trace_path, rules_path


def test_cli_perturb_exit_codes(tmp_path, capsys):
    trace_path, rules_path = _write(tmp_path, TRACE, RULES)
    # Blind spots exist (alter_goal / drop_constraint are missed).
    assert (
        main(["perturb", str(trace_path), "--rules", str(rules_path)]) == 1
    )
    out = capsys.readouterr().out
    assert "# Perturbation check" in out
    assert "Blind spots" in out

    # Only the caught perturbations: no blind spots.
    assert (
        main(
            [
                "perturb",
                str(trace_path),
                "--rules",
                str(rules_path),
                "--only",
                "stop_early",
                "--only",
                "accept_bad_result",
            ]
        )
        == 1
    )  # max_calls still misses both; see below for a clean run
    capsys.readouterr()
    assert (
        main(
            [
                "perturb",
                str(trace_path),
                "--rules",
                str(rules_path),
                "--only",
                "stop_early",
                "--format",
                "json",
            ]
        )
        == 1
    )
    data = json.loads(capsys.readouterr().out)
    assert data["perturbations"][0]["name"] == "stop_early"
    assert data["perturbations"][0]["verdict"] == "caught"

    # Clean run: only the two catching rules, only stop_early.
    clean_trace, clean_rules = _write(tmp_path, TRACE, RULES[:2])
    assert (
        main(
            [
                "perturb",
                str(clean_trace),
                "--rules",
                str(clean_rules),
                "--only",
                "stop_early",
            ]
        )
        == 0
    )
    capsys.readouterr()

    # Unreadable input is exit 2, like `check`.
    assert (
        main(
            [
                "perturb",
                str(tmp_path / "nope.jsonl"),
                "--rules",
                str(rules_path),
            ]
        )
        == 2
    )
    assert "error:" in capsys.readouterr().err


def test_cli_perturb_goal_flag(tmp_path, capsys):
    trace_path, rules_path = _write(tmp_path, TRACE, RULES)
    assert (
        main(
            [
                "perturb",
                str(trace_path),
                "--rules",
                str(rules_path),
                "--only",
                "alter_goal",
                "--goal",
                "Write a poem.",
            ]
        )
        == 1
    )
    assert "Write a poem." in capsys.readouterr().out
