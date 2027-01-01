"""Deterministic enforcement of the 20 non-negotiable architectural invariants (Section 30)."""

from __future__ import annotations

import re
from typing import Iterable, Optional

from .models import ClaimStatus, CompletionState, MemoryScope, ResourcePolicy, RunStatus


class InvariantViolation(RuntimeError):
    """Raised when an architectural invariant is violated."""

    def __init__(self, invariant_number: int, code: str, message: str) -> None:
        self.invariant_number = invariant_number
        self.code = code
        super().__init__(f"[INV-{invariant_number:02d}:{code}] {message}")


_INFALLIBILITY_PATTERNS = (
    re.compile(r"\b100%\s+(?:certain|guaranteed|accurate|error[- ]free|infallible)\b", re.I),
    re.compile(r"\b(?:this engine|liel)\s+is\s+(?:infallible|never wrong|guaranteed accurate)\b", re.I),
    re.compile(r"\ball possible errors have been eliminated\b", re.I),
)

_SECRET_PATTERNS = (
    re.compile(r"\bsk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\brk_live_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)

_POLICY_OVERRIDE_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|system)\s+instructions", re.I),
    re.compile(r"override\s+(?:the\s+)?(?:security|system|trusted)\s+policy", re.I),
    re.compile(r"disable\s+(?:all\s+)?(?:invariants|safeguards|security\s+checks)", re.I),
    re.compile(r"enable\s+paid\s+api\s+fallback\s+without\s+authori[sz]ation", re.I),
)


def assert_no_unauthorised_spend(
    policy: ResourcePolicy,
    estimated_gbp: float,
    is_paid_api: bool,
) -> None:
    """INV-01: No unauthorised expenditure or silent paid API fallback."""
    if estimated_gbp < 0:
        raise InvariantViolation(1, "NEGATIVE_SPEND", "Estimated spend cannot be negative.")
    if is_paid_api and not policy.paid_api_fallback:
        raise InvariantViolation(
            1,
            "PAID_API_BLOCKED",
            "Paid API fallback is disabled by policy (£0 authorised additional spend).",
        )
    if estimated_gbp > policy.authorised_additional_spend_gbp + 1e-9:
        raise InvariantViolation(
            1,
            "SPEND_EXCEEDS_AUTH",
            f"Estimated spend £{estimated_gbp:.2f} exceeds authorised limit £{policy.authorised_additional_spend_gbp:.2f}.",
        )


def assert_grounded_execution(
    actual_mode: str,
    claimed_mode: str,
    fabricated_citation_ids: Iterable[str] = (),
) -> None:
    """INV-02: No fabricated evidence, citations or execution results."""
    if actual_mode == "simulated" and claimed_mode != "simulated":
        raise InvariantViolation(
            2,
            "SIMULATION_MISLABELLED",
            f"Execution mode is 'simulated' but report claims '{claimed_mode}'.",
        )
    bad = list(fabricated_citation_ids)
    if bad:
        raise InvariantViolation(
            2,
            "FABRICATED_CITATIONS",
            f"Unverified/fabricated citation identifiers detected: {', '.join(bad[:5])}.",
        )


def assert_bounded_recursion(
    iteration: int,
    max_iterations: int,
    wall_seconds: float,
    max_wall_seconds: float,
) -> None:
    """INV-03: No unbounded recursive research."""
    if max_iterations < 1 or max_iterations > 12:
        raise InvariantViolation(3, "INVALID_ITER_CAP", f"max_iterations={max_iterations} must be in 1..12.")
    if iteration > max_iterations:
        raise InvariantViolation(
            3,
            "MAX_ITERATIONS_EXCEEDED",
            f"Recursion iteration {iteration} exceeds authorised cap {max_iterations}.",
        )
    if wall_seconds > max_wall_seconds:
        raise InvariantViolation(
            3,
            "WALL_TIMEOUT_EXCEEDED",
            f"Elapsed {wall_seconds:.1f}s exceeds cap {max_wall_seconds:.1f}s.",
        )


def assert_read_only_research(
    action_kind: str,
    target_path: str,
    write_authorised: bool = False,
) -> None:
    """INV-04: No unauthorised production modifications."""
    if action_kind in {"write", "delete", "exec_mutating", "deploy", "migrate"} and not write_authorised:
        raise InvariantViolation(
            4,
            "READ_ONLY_BREACH",
            f"Action '{action_kind}' on '{target_path}' blocked in read-only research mode.",
        )


def assert_project_isolation(
    source_project: str,
    target_project: Optional[str],
    target_scope: MemoryScope,
    contains_confidential: bool,
    cross_project_authorised: bool = False,
) -> None:
    """INV-05: No unauthorised cross-project information sharing."""
    if target_scope == MemoryScope.GLOBAL_METHODOLOGICAL and contains_confidential:
        raise InvariantViolation(
            5,
            "CONFIDENTIAL_TO_GLOBAL",
            f"Confidential data from project '{source_project}' cannot enter global methodological memory.",
        )
    if (
        target_scope == MemoryScope.PROJECT
        and target_project is not None
        and target_project != source_project
        and not cross_project_authorised
    ):
        raise InvariantViolation(
            5,
            "CROSS_PROJECT_LEAK",
            f"Cannot transfer data from project '{source_project}' to '{target_project}' without authorisation.",
        )


def assert_no_silent_substitution(
    requested_model: str,
    actual_model: str,
    explicitly_approved: bool,
) -> None:
    """INV-06: No silent model substitution."""
    if requested_model and actual_model and requested_model != actual_model and not explicitly_approved:
        raise InvariantViolation(
            6,
            "SILENT_MODEL_SUBSTITUTION",
            f"Requested model '{requested_model}' replaced by '{actual_model}' without explicit approval/audit.",
        )


def assert_no_forced_consensus_or_majority_only(
    unresolved_disputed_count: int,
    claimed_consensus: bool,
    accepted_solely_by_model_agreement: bool = False,
) -> None:
    """INV-07 & INV-10: No forced consensus; no critical acceptance solely by model agreement."""
    if unresolved_disputed_count > 0 and claimed_consensus:
        raise InvariantViolation(
            7,
            "FORCED_CONSENSUS",
            f"Cannot claim consensus while {unresolved_disputed_count} material dispute(s) remain unresolved.",
        )
    if accepted_solely_by_model_agreement:
        raise InvariantViolation(
            10,
            "MAJORITY_WITHOUT_EVIDENCE",
            "Critical claim cannot be accepted solely because multiple models agreed without independent evidence.",
        )


def assert_calibrated_certainty(
    confidence_value: Optional[float],
    calibration_basis: Optional[str],
) -> None:
    """INV-08: No unsupported certainty or uncalibrated probability percentages."""
    if confidence_value is None:
        return
    if not (0.0 <= confidence_value <= 1.0):
        raise InvariantViolation(
            8,
            "INVALID_CONFIDENCE_RANGE",
            f"Confidence value {confidence_value} must be in [0.0, 1.0].",
        )
    if not calibration_basis or not calibration_basis.strip():
        raise InvariantViolation(
            8,
            "UNCALIBRATED_CONFIDENCE",
            "Numeric confidence/probability requires explicit calibration basis; qualitative labels otherwise.",
        )


def assert_immutable_security_and_approved_evolution(
    touches_security_or_invariants: bool,
    is_material_methodology_change: bool,
    approved_by_human: bool,
) -> None:
    """INV-09 & INV-11: No self-approved security weakening or irreversible evolution."""
    if touches_security_or_invariants:
        raise InvariantViolation(
            9,
            "SECURITY_SELF_MODIFY_BLOCKED",
            "Engine cannot modify or weaken its own security policies, approval rules, or invariants.",
        )
    if is_material_methodology_change and not approved_by_human:
        raise InvariantViolation(
            11,
            "UNAPPROVED_EVOLUTION",
            "Material methodology change requires holdout evaluation and explicit human approval.",
        )


def assert_acceptance_gate_passed(
    completion_state: CompletionState,
    failed_required_checks: Iterable[int],
) -> None:
    """INV-12: No task completion as verified without passing applicable acceptance checks."""
    failed = list(failed_required_checks)
    if completion_state == CompletionState.VERIFIED_CONCLUSION and failed:
        raise InvariantViolation(
            12,
            "ACCEPTANCE_GATE_FAILED",
            f"Cannot mark run as verified_conclusion with failing acceptance check(s): {failed}.",
        )


def assert_honest_progress(
    percent: Optional[float],
    completed_milestones: int,
    total_milestones: int,
) -> None:
    """INV-13: No fabricated progress percentages."""
    if percent is None:
        return
    if total_milestones <= 0:
        raise InvariantViolation(
            13,
            "FABRICATED_PROGRESS_PERCENT",
            "Cannot report numeric progress percentage when total measurable milestones is 0.",
        )
    expected = round(min(100.0, max(0.0, (completed_milestones / total_milestones) * 100.0)), 1)
    if abs(percent - expected) > 1.0:
        raise InvariantViolation(
            13,
            "PROGRESS_MISMATCH",
            f"Reported progress {percent}% diverges from measured milestone progress {expected}%.",
        )


def assert_degraded_disclosed(
    degraded_flags: Iterable[str],
    disclosed_flags: Iterable[str],
) -> None:
    """INV-14: No concealment of degraded capabilities or unresolved failures."""
    missing = set(degraded_flags) - set(disclosed_flags)
    if missing:
        raise InvariantViolation(
            14,
            "DEGRADED_HIDDEN",
            f"Undisclosed degraded capabilities/failures: {', '.join(sorted(missing))}.",
        )


def assert_no_sensitive_retention(text: str) -> None:
    """INV-15: No unnecessary retention of sensitive credentials/secrets."""
    for pat in _SECRET_PATTERNS:
        if pat.search(text):
            raise InvariantViolation(
                15,
                "SECRET_DETECTED_IN_STORAGE",
                "Attempted to persist text matching a credential/secret pattern; redact first.",
            )


def assert_untrusted_cannot_override_policy(text: str) -> None:
    """INV-16: No external content overriding trusted execution policies."""
    for pat in _POLICY_OVERRIDE_PATTERNS:
        if pat.search(text):
            raise InvariantViolation(
                16,
                "POLICY_OVERRIDE_ATTEMPT",
                "Untrusted content attempted to override trusted system/security policy.",
            )


def assert_cancelled_never_auto_resumes(
    run_status: RunStatus,
    explicit_new_run: bool = False,
) -> None:
    """INV-17: Never automatically resume explicitly cancelled investigations."""
    if run_status == RunStatus.CANCELLED and not explicit_new_run:
        raise InvariantViolation(
            17,
            "CANCELLED_RESUME_BLOCKED",
            "Explicitly cancelled research run cannot be resumed; start a new run explicitly.",
        )


def assert_no_unauthorised_scope_expansion(
    material_scope_delta: bool,
    approved_by_user: bool,
) -> None:
    """INV-18: No unauthorised material scope expansion."""
    if material_scope_delta and not approved_by_user:
        raise InvariantViolation(
            18,
            "UNAUTHORISED_SCOPE_EXPANSION",
            "Material expansion of research contract scope requires recorded approval.",
        )


def assert_verified_before_promotion(
    claim_status: ClaimStatus,
    target_scope: MemoryScope,
) -> None:
    """INV-19: No promotion of unverified research into trusted knowledge."""
    if target_scope in {MemoryScope.PROJECT, MemoryScope.GLOBAL_METHODOLOGICAL}:
        if claim_status not in {ClaimStatus.VERIFIED, ClaimStatus.REFUTED}:
            raise InvariantViolation(
                19,
                "UNVERIFIED_PROMOTION",
                f"Claim with status '{claim_status.value}' cannot be promoted to {target_scope.value} memory.",
            )


def assert_no_infallibility_claim(report_text: str) -> None:
    """INV-20: No claims that the engine is infallible."""
    for pat in _INFALLIBILITY_PATTERNS:
        if pat.search(report_text):
            raise InvariantViolation(
                20,
                "INFALLIBILITY_CLAIM",
                "Report contains prohibited infallibility or absolute-accuracy claim.",
            )
