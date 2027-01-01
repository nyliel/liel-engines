"""Research Control Engine: suitability assessment, versioned contracts, scope guard, and Grill-Me frontier."""

from __future__ import annotations

import re
from typing import Any, Optional

from .invariants import assert_no_unauthorised_scope_expansion
from .models import (
    ClarificationNode,
    DataClassification,
    IntensityLevel,
    ResearchContract,
    ResourcePolicy,
    ScopeChangeProposal,
    SuitabilityAssessment,
    new_id,
)

_BYPASS_PATTERNS = (
    re.compile(r"^\s*(?:translate|fix grammar|proofread|spellcheck|summarise this sentence|what is \d+\s*[\+\-\*/]\s*\d+)\b", re.I),
    re.compile(r"^\s*(?:convert|define|how do you spell|capital of|what year did)\b", re.I),
)

_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "financial": ("pricing", "margin", "commission", "break-even", "roi", "unit economics", "financial", "vat", "tax", "revenue", "cost", "discount"),
    "commercial": ("commercial", "strategy", "affiliate", "partnership", "market", "competitor", "acquisition", "channel", "pricing"),
    "legal_regulatory": ("legal", "regulatory", "compliance", "gphc", "asa", "gdpr", "ico", "contract", "tax", "vat", "fca", "cma", "statute"),
    "clinical_pharma": ("clinical", "pharmaceutical", "bnf", "nice", "mhra", "patient", "drug", "medicine", "pharmacy", "trial"),
    "security": ("security", "vulnerability", "threat", "injection", "sandbox", "auth", "rls", "secret", "exfiltrat"),
    "architecture": ("architecture", "framework", "orchestration", "database", "migration", "system design", "scalab", "benchmark"),
    "mathematical": ("model", "equation", "formula", "statistical", "sensitivity", "counterfactual", "probability", "variance"),
}

_HIGH_STAKES_WORDS = (
    "launch", "pricing", "contract", "legal", "regulatory", "tax", "vat", "patient",
    "clinical", "production", "security", "investment", "budget", "rollout", "irreversible",
    "architecture", "enterprise", "partnership", "strategy", "audit",
)

_DEEP_WORDS = (
    "comprehensive", "deep", "exhaustive", "rigorous", "independent", "adversarial",
    "challenge", "validate", "verify", "sensitivity", "counterfactual", "benchmark",
    "compare", "evaluate", "research", "investigate", "ecosystem", "multi-agent",
)


def assess_research_request(
    objective: str,
    context: Optional[dict[str, Any]] = None,
    policy: Optional[ResourcePolicy] = None,
    requested_level: Optional[IntensityLevel] = None,
) -> SuitabilityAssessment:
    """Deterministically assess whether research is needed and assign IntensityLevel 0..4."""
    ctx = context or {}
    text = objective.strip()
    lower = text.lower()
    words = text.split()

    # Check explicit bypass patterns first unless caller forced a level.
    is_trivial = len(words) <= 14 and any(p.search(text) for p in _BYPASS_PATTERNS)
    if requested_level is None and is_trivial and not any(w in lower for w in _HIGH_STAKES_WORDS):
        return SuitabilityAssessment(
            objective=text,
            intensity=IntensityLevel.BYPASS,
            bypass=True,
            complexity_score=0.05,
            uncertainty_score=0.05,
            stakes_score=0.05,
            reversibility_score=0.95,
            specialist_domains=[],
            rationale="Simple, low-stakes, reversible request; return directly to host agent without orchestration.",
            recommended_roles=[],
            estimated_tasks=0,
            estimated_resource_units=0.0,
            requires_clarification=False,
        )

    domains = [d for d, kws in _DOMAIN_KEYWORDS.items() if any(k in lower for k in kws)]
    high_stakes_hits = sum(1 for w in _HIGH_STAKES_WORDS if w in lower)
    deep_hits = sum(1 for w in _DEEP_WORDS if w in lower)

    complexity = min(1.0, 0.15 + 0.12 * len(domains) + 0.015 * max(0, len(words) - 8) + 0.08 * deep_hits)
    uncertainty = min(1.0, 0.2 + (0.25 if any(w in lower for w in ("whether", "should", "best", "compare", "trade-off", "uncertain", "optimal", "evaluate")) else 0.0) + 0.08 * deep_hits)
    stakes = min(1.0, 0.15 + 0.18 * high_stakes_hits + (0.2 if ctx.get("irreversible") else 0.0))
    reversibility = max(0.05, 0.9 - 0.15 * high_stakes_hits - (0.3 if ctx.get("irreversible") else 0.0))

    composite = 0.35 * complexity + 0.25 * uncertainty + 0.30 * stakes + 0.10 * (1.0 - reversibility)

    if requested_level is not None:
        intensity = requested_level
    elif composite < 0.28 and len(domains) == 0:
        intensity = IntensityLevel.BYPASS
    elif composite < 0.42:
        intensity = IntensityLevel.RAPID
    elif composite < 0.62:
        intensity = IntensityLevel.STANDARD
    elif composite < 0.82:
        intensity = IntensityLevel.DEEP
    else:
        intensity = IntensityLevel.EXHAUSTIVE

    from ..interrogation.completeness import infer_multidisciplinary_lenses, roles_for_lenses
    inferred_lenses = infer_multidisciplinary_lenses(text, ctx)
    # Sparse commercial/programme prompts still escalate when >=3 specialist lenses are implied.
    if requested_level is None and intensity < IntensityLevel.DEEP and len(inferred_lenses) >= 5:
        intensity = IntensityLevel.DEEP
    elif requested_level is None and intensity < IntensityLevel.STANDARD and len(inferred_lenses) >= 3:
        intensity = IntensityLevel.STANDARD

    roles = _select_minimum_roles(intensity, domains)
    for lens_role in roles_for_lenses(inferred_lenses):
        if intensity >= IntensityLevel.STANDARD and lens_role not in roles:
            roles.append(lens_role)
    est_tasks = len(roles)
    est_units = round(est_tasks * (3.0 if intensity <= 1 else 6.0 if intensity == 2 else 10.0), 1)
    if policy and est_units > policy.max_resource_units:
        rationale_suffix = f" (capped to policy limit {policy.max_resource_units} units)"
        est_units = policy.max_resource_units
    else:
        rationale_suffix = ""

    frontier = build_clarification_frontier(text, ctx, intensity, domains)
    blocking = [n for n in frontier if n.blocking and not n.is_fact_resolvable and n.answer is None]

    return SuitabilityAssessment(
        objective=text,
        intensity=intensity,
        bypass=(intensity == IntensityLevel.BYPASS),
        complexity_score=round(complexity, 3),
        uncertainty_score=round(uncertainty, 3),
        stakes_score=round(stakes, 3),
        reversibility_score=round(reversibility, 3),
        specialist_domains=domains,
        rationale=(
            f"Composite score {composite:.2f} (domains={len(domains)}, stakes={stakes:.2f}, "
            f"uncertainty={uncertainty:.2f}) -> Level {int(intensity)} ({intensity.label}){rationale_suffix}."
        ),
        recommended_roles=roles,
        estimated_tasks=est_tasks,
        estimated_resource_units=est_units,
        requires_clarification=bool(blocking and ctx.get("interactive_clarification", False)),
        clarification_frontier=frontier,
    )


def _select_minimum_roles(intensity: IntensityLevel, domains: list[str]) -> list[str]:
    """Select the smallest team capable of satisfying the assurance level."""
    if intensity == IntensityLevel.BYPASS:
        return []
    if intensity == IntensityLevel.RAPID:
        return ["primary_investigator"]
    if intensity == IntensityLevel.STANDARD:
        roles = ["primary_investigator", "source_verifier", "evidence_synthesis"]
        if "financial" in domains or "mathematical" in domains:
            roles.append("mathematical_auditor")
        return roles
    # DEEP or EXHAUSTIVE
    roles = ["primary_investigator", "alternative_analyst", "adversarial_reviewer", "source_verifier"]
    if "financial" in domains or "mathematical" in domains:
        roles.append("financial_modeller")
        roles.append("mathematical_auditor")
    if "legal_regulatory" in domains:
        roles.append("regulatory_assessor")
    if "commercial" in domains:
        roles.append("commercial_strategist")
    if "security" in domains:
        roles.append("security_analyst")
    roles.append("independent_auditor")
    if intensity == IntensityLevel.EXHAUSTIVE:
        roles.append("sensitivity_analyst")
    return roles


def build_clarification_frontier(
    objective: str,
    context: dict[str, Any],
    intensity: IntensityLevel,
    domains: list[str],
) -> list[ClarificationNode]:
    """Build dependency-ordered Grill-Me clarification tree (decisions only, never lookupable facts)."""
    if intensity <= IntensityLevel.RAPID:
        return []
    nodes: list[ClarificationNode] = []
    if not context.get("jurisdiction") and ("legal_regulatory" in domains or "financial" in domains):
        nodes.append(
            ClarificationNode(
                question_id="Q1",
                title="Target jurisdiction",
                body="Which jurisdiction governs legal, tax, and regulatory rules for this investigation?",
                recommended_answer="United Kingdom (England & Wales / HMRC / UK regulators)",
                depends_on=[],
                is_fact_resolvable=bool(context.get("detected_jurisdiction")),
                resolved_fact=context.get("detected_jurisdiction"),
                blocking=not bool(context.get("detected_jurisdiction")),
            )
        )
    if not context.get("resource_budget_confirmed") and intensity >= IntensityLevel.DEEP:
        nodes.append(
            ClarificationNode(
                question_id="Q2",
                title="Authorised spend and provider policy",
                body="Keep default Intelligence First policy with paid API fallback disabled and £0 additional spend?",
                recommended_answer="Yes — Intelligence First, £0 additional spend, subscription/local tools only",
                depends_on=[],
                blocking=False,
            )
        )
    if not context.get("decision_deadline") and intensity == IntensityLevel.EXHAUSTIVE:
        nodes.append(
            ClarificationNode(
                question_id="Q3",
                title="Acceptance threshold",
                body="Should unresolved evidence gaps return an evidence-limited conclusion rather than forcing a recommendation?",
                recommended_answer="Yes — return evidence-limited or conditional conclusion when evidence cannot settle the claim",
                depends_on=["Q1"] if nodes else [],
                blocking=False,
            )
        )
    return nodes


def recompute_frontier(
    nodes: list[ClarificationNode],
    answers: dict[str, str],
) -> list[ClarificationNode]:
    """Apply user answers and return the newly unlocked Grill-Me decision frontier."""
    by_id = {n.question_id: n for n in nodes}
    for qid, ans in answers.items():
        if qid in by_id:
            by_id[qid].answer = ans
    frontier: list[ClarificationNode] = []
    for n in nodes:
        if n.answer is not None or n.is_fact_resolvable:
            continue
        deps_settled = all(
            (d not in by_id) or (by_id[d].answer is not None) or by_id[d].is_fact_resolvable
            for d in n.depends_on
        )
        if deps_settled:
            frontier.append(n)
    return frontier


def create_research_contract(
    run_id: str,
    assessment: SuitabilityAssessment,
    *,
    project_context: str = "default",
    scope: Optional[list[str]] = None,
    constraints: Optional[list[str]] = None,
    deliverables: Optional[list[str]] = None,
    acceptance_criteria: Optional[list[str]] = None,
    exclusions: Optional[list[str]] = None,
    assumptions: Optional[list[str]] = None,
    evidence_standards: Optional[list[str]] = None,
    policy: Optional[ResourcePolicy] = None,
    data_classification: DataClassification = DataClassification.INTERNAL,
    jurisdiction: Optional[str] = None,
    version: int = 1,
    approved_by_user: bool = False,
) -> ResearchContract:
    """Create a versioned ResearchContract enforcing explicit scope and standards."""
    pol = policy or ResourcePolicy()
    default_scope = scope or [
        f"Investigate objective: {assessment.objective}",
        *(f"Cover specialist domain: {d}" for d in assessment.specialist_domains),
    ]
    default_constraints = constraints or [
        "Read-only research default; no production modifications",
        f"Paid API fallback disabled; additional spend cap £{pol.authorised_additional_spend_gbp:.2f}",
        f"Bounded recursion max {pol.max_iterations} iteration(s)",
    ]
    default_deliverables = deliverables or [
        "Structured claim-level evidence ledger",
        "Contradictions and preserved dissent register",
        "Independent assurance verdict against 12-point acceptance gate",
        "Concise decision-ready findings with explicit limitations",
    ]
    default_criteria = acceptance_criteria or [
        "Every material factual claim links to a verified or explicitly qualified source",
        "Material calculations independently reproduced deterministically",
        "At least one adversarial challenge performed for Standard/Deep/Exhaustive runs",
        "No unresolved silent substitutions, fabricated citations, or uncalibrated probabilities",
    ]
    default_standards = evidence_standards or [
        "Distinguish primary official sources from secondary summaries",
        "Verify source independence before counting corroboration",
        "Label uncertainty, inference, and modelling explicitly",
    ]
    return ResearchContract(
        contract_id=new_id("ctr"),
        run_id=run_id,
        version=version,
        objective=assessment.objective,
        scope=default_scope,
        constraints=default_constraints,
        deliverables=default_deliverables,
        acceptance_criteria=default_criteria,
        exclusions=exclusions or ["Production code deployment", "Unauthorised paid external services"],
        assumptions=assumptions or [],
        evidence_standards=default_standards,
        resource_boundaries=pol.to_dict(),
        project_context=project_context,
        data_classification=data_classification,
        assurance_level=assessment.intensity,
        jurisdiction=jurisdiction,
        approved_by_user=approved_by_user,
    )


def check_scope_drift(
    contract: ResearchContract,
    candidate_task_title: str,
    candidate_description: str,
    *,
    approved: bool = False,
) -> Optional[ScopeChangeProposal]:
    """Detect material scope expansion outside the approved contract (INV-18)."""
    combined = f"{candidate_task_title} {candidate_description}".lower()
    # Check exclusions first
    for excl in contract.exclusions:
        excl_tokens = {t for t in re.findall(r"[a-z]{4,}", excl.lower())}
        if excl_tokens and sum(1 for t in excl_tokens if t in combined) >= max(1, len(excl_tokens) // 2 + 1):
            proposal = ScopeChangeProposal(
                proposal_id=new_id("scp"),
                run_id=contract.run_id,
                from_version=contract.version,
                proposed_addition=candidate_task_title,
                rationale=f"Candidate task overlaps contract exclusion: '{excl}'.",
                material=True,
                approved=approved if approved else None,
            )
            assert_no_unauthorised_scope_expansion(material_scope_delta=True, approved_by_user=approved)
            return proposal

    # Check lexical overlap with contract objective + scope
    scope_text = " ".join([contract.objective, *contract.scope]).lower()
    scope_tokens = {t for t in re.findall(r"[a-z]{4,}", scope_text)}
    cand_tokens = {t for t in re.findall(r"[a-z]{4,}", combined)}
    out_of_scope_signals = ("rewrite entire", "deploy to production", "modify database schema", "send email campaign", "launch paid ads")
    if any(sig in combined for sig in out_of_scope_signals) or (cand_tokens and scope_tokens and len(cand_tokens & scope_tokens) == 0 and len(cand_tokens) >= 4):
        proposal = ScopeChangeProposal(
            proposal_id=new_id("scp"),
            run_id=contract.run_id,
            from_version=contract.version,
            proposed_addition=candidate_task_title,
            rationale="Candidate task introduces material scope outside current contract terms.",
            material=True,
            approved=approved if approved else None,
        )
        assert_no_unauthorised_scope_expansion(material_scope_delta=True, approved_by_user=approved)
        return proposal
    return None
