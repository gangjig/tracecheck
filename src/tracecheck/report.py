"""Render a check run as Markdown or JSON, plus perturbation reports."""

from __future__ import annotations

import json

from .perturb import PerturbationOutcome, PerturbationReport
from .rules import Result
from .trace import Trace


def report_to_dict(trace: Trace, results: list[Result]) -> dict:
    passed = sum(1 for r in results if r.ok)
    return {
        "metric": "tracecheck",
        "trace": trace.summary(),
        "rules": [r.to_dict() for r in results],
        "passed": passed,
        "failed": len(results) - passed,
        "ok": passed == len(results),
    }


def render_json(trace: Trace, results: list[Result]) -> str:
    return json.dumps(report_to_dict(trace, results), indent=2) + "\n"


def render_markdown(trace: Trace, results: list[Result]) -> str:
    summary = trace.summary()
    tools = (
        ", ".join(
            f"{name} × {count}"
            for name, count in sorted(summary["tools"].items())
        )
        or "(none)"
    )
    passed = sum(1 for r in results if r.ok)
    lines = [
        "# Trace check",
        "",
        f"Trace: {summary['events']} events, {summary['tool_calls']} tool "
        f"calls ({tools}); final event: "
        f"{'yes' if summary['has_final'] else 'no'}.",
        "",
        "| # | Rule | Result | Detail |",
        "|---:|---|---|---|",
    ]
    for index, result in enumerate(results, start=1):
        status = "PASS" if result.ok else "**FAIL**"
        lines.append(
            f"| {index} | {result.rule.describe()} | {status} | "
            f"{result.message} |"
        )
    lines += [
        "",
        f"**{passed}/{len(results)} rules passed.**",
        "",
    ]
    return "\n".join(lines)


def perturbation_report_to_dict(report: PerturbationReport) -> dict:
    baseline_passed = sum(1 for r in report.baseline if r.ok)
    return {
        "metric": "tracecheck-perturb",
        "trace": report.trace.summary(),
        "baseline": {
            "rules": [r.to_dict() for r in report.baseline],
            "passed": baseline_passed,
            "failed": len(report.baseline) - baseline_passed,
        },
        "perturbations": [
            {
                "name": outcome.name,
                "description": outcome.description,
                "applicable": outcome.applicable,
                "verdict": outcome.verdict,
                "caught_by": [r.rule.describe() for r in outcome.caught_by],
                "missed_by": [r.rule.describe() for r in outcome.missed_by],
                "already_failing": [
                    r.rule.describe() for r in outcome.already_failing
                ],
            }
            for outcome in report.outcomes
        ],
        "blind_spots": [
            {"rule": rule.describe(), "missed": names}
            for rule, names in report.blind_spots
        ],
        "blind_spot_count": sum(
            len(names) for _, names in report.blind_spots
        ),
        "ok": report.ok,
    }


def render_perturbation_json(report: PerturbationReport) -> str:
    return json.dumps(perturbation_report_to_dict(report), indent=2) + "\n"


def _outcome_row(outcome: PerturbationOutcome) -> str:
    if not outcome.applicable:
        return (
            f"| {outcome.name} | not applicable | — | — | "
            f"{outcome.description} |"
        )
    caught = ", ".join(r.rule.describe() for r in outcome.caught_by) or "—"
    missed = ", ".join(r.rule.describe() for r in outcome.missed_by) or "—"
    verdict = {
        "caught": "CAUGHT",
        "missed": "**MISSED**",
        "inconclusive": "inconclusive",
    }[outcome.verdict]
    return f"| {outcome.name} | {verdict} | {caught} | {missed} | {outcome.description} |"


def render_perturbation_markdown(report: PerturbationReport) -> str:
    summary = report.trace.summary()
    tools = (
        ", ".join(
            f"{name} × {count}"
            for name, count in sorted(summary["tools"].items())
        )
        or "(none)"
    )
    baseline_passed = sum(1 for r in report.baseline if r.ok)
    lines = [
        "# Perturbation check",
        "",
        f"Trace: {summary['events']} events, {summary['tool_calls']} tool "
        f"calls ({tools}); final event: "
        f"{'yes' if summary['has_final'] else 'no'}.",
        "",
        f"Baseline: {baseline_passed}/{len(report.baseline)} rules passed. "
        f"Rules that already fail on the original trace cannot catch a "
        f"perturbation and are excluded below.",
        "",
        "| Perturbation | Verdict | Caught by | Missed by | What changed |",
        "|---|---|---|---|---|",
    ]
    lines += [_outcome_row(outcome) for outcome in report.outcomes]
    lines += [""]
    if report.blind_spots:
        lines.append("## Blind spots")
        lines.append("")
        for rule, names in report.blind_spots:
            lines.append(f"- {rule.describe()}: missed {', '.join(names)}")
        lines.append("")
    blind_total = sum(len(names) for _, names in report.blind_spots)
    lines.append(
        f"**{blind_total} blind spot(s) in {len(report.blind_spots)} rule(s).**"
        if blind_total
        else "**No blind spots: every applicable perturbation was caught.**"
    )
    lines.append("")
    return "\n".join(lines)
