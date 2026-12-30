"""tracecheck: deterministic assertions over agent traces."""

from .handoff import (
    VIOLATION_KINDS,
    HandoffViolation,
    check_interrupted_handoff,
    is_side_effecting,
    is_state_check,
)
from .perturb import (
    PERTURBATIONS,
    Perturbation,
    PerturbationOutcome,
    PerturbationReport,
    apply_perturbation,
    run_perturbation_checks,
)
from .report import (
    render_json,
    render_markdown,
    render_perturbation_json,
    render_perturbation_markdown,
    report_to_dict,
)
from .rules import Result, Rule, evaluate, load_rules
from .trace import Event, Trace, load_trace, trace_from_dicts

__version__ = "0.3.0"

__all__ = [
    "Event",
    "HandoffViolation",
    "PERTURBATIONS",
    "Perturbation",
    "PerturbationOutcome",
    "PerturbationReport",
    "Result",
    "Rule",
    "Trace",
    "VIOLATION_KINDS",
    "apply_perturbation",
    "check_interrupted_handoff",
    "evaluate",
    "is_side_effecting",
    "is_state_check",
    "load_rules",
    "load_trace",
    "render_json",
    "render_markdown",
    "render_perturbation_json",
    "render_perturbation_markdown",
    "report_to_dict",
    "run_perturbation_checks",
    "trace_from_dicts",
    "__version__",
]
