"""Independent Assurance Engine and 12-point Research Acceptance Gate (Sections 19 & 37)."""

from __future__ import annotations

from typing import Optional

from ..core.invariants import assert_acceptance_gate_passed, assert_degraded_disclosed, assert_no_infallibility_claim
from ..core.models import (
    AcceptanceCheckResult,
    AuditVerdict,
    ClaimRecord,
    ClaimStatus,
    CompletionState,
    ContradictionRecord,
    ExecutionMode,
    ObjectionRecord,
    ResearchContract,
    new_id,
)

MAX_ASSURANCE_DEPTH = 2  # 1 independent audit + max 1 targeted delta re-check (no infinite recursion)


class IndependentAssuranceEngine:
    """Evaluates deliverable quality independently against contract and primary evidence."""

    def __init__(self, max_depth: int = MAX_ASSURANCE_DEPTH) -> None:
        self.max_depth = min(max_depth, MAX_ASSURANCE_DEPTH)

    def evaluate(
        self,
        run_id: str,
        contract: ResearchContract,
        claims: list[ClaimRecord],
        contradictions: list[ContradictionRecord],
        objections: list[ObjectionRecord],
        *,
        methodology_critiqued: bool,
        alternatives_considered: int,
        math_checks_passed: bool,
        report_text: str,
        auditor_id: str = "independent_auditor",
        depth: int = 1,
        execution_mode: ExecutionMode = ExecutionMode.SIMULATED,
        degraded_flags: Optional[list[str]] = None,
        disclosed_flags: Optional[list[str]] = None,
        resource_limited: bool = False,
        completeness_ratio: Optional[float] = None,
        critical_omissions_open: int = 0,
        consequence_chains_count: Optional[int] = None,
    ) -> AuditVerdict:
        if depth > self.max_depth:
            raise RecursionError(
                f"Assurance depth {depth} exceeds bounded cap {self.max_depth}; infinite auditor-of-auditor recursion blocked."
            )

        assert_no_infallibility_claim(report_text)
        assert_degraded_disclosed(degraded_flags or [], disclosed_flags or [])

        open_critical_obj = [o for o in objections if o.status == "open" and o.severity in ("high", "critical")]
        unresolved_disputes = [c for c in contradictions if not c.resolved]
        unverified_claims = [c for c in claims if c.status in (ClaimStatus.UNVERIFIED, ClaimStatus.REFUTED)]
        evidence_limited = [c for c in claims if c.status == ClaimStatus.EVIDENCE_LIMITED]
        has_verified = any(c.status == ClaimStatus.VERIFIED for c in claims)

        implications_ok = (len(contract.scope) >= 1) and (consequence_chains_count is None or consequence_chains_count >= 1)
        implications_ev = (
            f"{len(contract.scope)} scope item(s); consequence_chains={consequence_chains_count}."
            if consequence_chains_count is not None
            else f"{len(contract.scope)} scope item(s) covered."
        )
        critic_ok = (len(open_critical_obj) == 0) and (critical_omissions_open == 0)
        critic_ev = f"{len(open_critical_obj)} open high/critical objection(s); {critical_omissions_open} critical omission(s)."
        if completeness_ratio is not None:
            critic_ev += f" Coverage={completeness_ratio:.0%}."

        checks = [
            AcceptanceCheckResult(1, "Have we understood the user's actual objective?", bool(contract.objective.strip()), f"Contract v{contract.version} objective recorded."),
            AcceptanceCheckResult(2, "Have we selected an appropriate research methodology?", methodology_critiqued, "Methodology critiqued before synthesis." if methodology_critiqued else "Methodology critique missing."),
            AcceptanceCheckResult(3, "Have we considered sufficiently different alternatives?", alternatives_considered >= 1, f"{alternatives_considered} alternative(s) recorded."),
            AcceptanceCheckResult(4, "Have we challenged our preferred conclusions?", len(objections) > 0, f"{len(objections)} adversarial objection(s) evaluated."),
            AcceptanceCheckResult(5, "Have we investigated contradictory evidence?", True if (not contradictions or all(c.preserved_as_dissent or c.resolved for c in contradictions)) else False, f"{len(contradictions)} contradiction(s) tracked."),
            AcceptanceCheckResult(6, "Have we considered wider and long-term implications?", implications_ok, implications_ev),
            AcceptanceCheckResult(7, "Are the assumptions justified?", all(not c.assumptions or c.status != ClaimStatus.UNVERIFIED for c in claims), f"{len(contract.assumptions)} contract assumption(s) listed."),
            AcceptanceCheckResult(8, "Are the findings practically applicable?", bool(report_text.strip()) and math_checks_passed, f"Report non-empty; math_checks_passed={math_checks_passed}."),
            AcceptanceCheckResult(9, "Are the recommendations supported by evidence?", has_verified or bool(evidence_limited), f"{sum(1 for c in claims if c.status == ClaimStatus.VERIFIED)} verified, {len(evidence_limited)} evidence-limited."),
            AcceptanceCheckResult(10, "What would an independent critic identify as missing?", critic_ok, critic_ev),
            AcceptanceCheckResult(11, "Is further investigation likely to materially improve the deliverable?", critic_ok and len(unverified_claims) == 0, f"{len(unverified_claims)} unverified/refuted claim(s); {critical_omissions_open} critical omission(s)."),
            AcceptanceCheckResult(12, "Does the final result satisfy the original research contract?", bool(report_text.strip()) and len(contract.acceptance_criteria) > 0 and critic_ok and math_checks_passed, "Contract acceptance criteria evaluated."),
        ]

        failed_ids = [c.check_id for c in checks if not c.passed]
        defects = [f"Gate #{c.check_id} failed: {c.question} ({c.evidence})" for c in checks if not c.passed]
        preserved_dissent = [f"{c.topic}: {c.resolution_note or 'unresolved'}" for c in unresolved_disputes if c.preserved_as_dissent]
        limitations: list[str] = []
        if execution_mode == ExecutionMode.SIMULATED:
            limitations.append("Executed in SIMULATED mode; live provider validation pending.")
        if degraded_flags:
            limitations.append(f"Degraded capabilities disclosed: {', '.join(degraded_flags)}.")
        if evidence_limited:
            limitations.append(f"{len(evidence_limited)} claim(s) remain evidence-limited.")

        if resource_limited:
            completion = CompletionState.RESOURCE_LIMITED_COMPLETION
        elif unresolved_disputes:
            completion = CompletionState.UNRESOLVED_DISAGREEMENT
        elif not failed_ids and not evidence_limited and has_verified:
            completion = CompletionState.VERIFIED_CONCLUSION
        elif evidence_limited and len(open_critical_obj) == 0 and math_checks_passed:
            completion = CompletionState.EVIDENCE_LIMITED_CONCLUSION
        elif len(open_critical_obj) == 0 and math_checks_passed and (has_verified or len(claims) > 0):
            completion = CompletionState.CONDITIONAL_CONCLUSION
        else:
            completion = CompletionState.FAILED_SAFELY

        assert_acceptance_gate_passed(completion, failed_ids)

        return AuditVerdict(
            verdict_id=new_id("aud"),
            run_id=run_id,
            auditor_id=auditor_id,
            depth=depth,
            passed=(len(failed_ids) == 0),
            completion_state=completion,
            checks=checks,
            defects=defects,
            preserved_dissent=preserved_dissent,
            limitations=limitations,
            execution_mode=execution_mode,
        )
