"""tracecheck: deterministic assertions over agent traces."""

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

__version__ = "0.2.0"

__all__ = [
    "Event",
    "PERTURBATIONS",
    "Perturbation",
    "PerturbationOutcome",
    "PerturbationReport",
    "Result",
    "Rule",
    "Trace",
    "apply_perturbation",
    "evaluate",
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
