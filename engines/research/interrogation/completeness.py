"""Proactive requirement discovery, multidisciplinary coverage, 2nd/3rd-order consequences, and omission detection.

Designed to prevent repeated manual user corrections by independently surfacing
foreseeable commercial, legal/tax, ethical, fraud, technical, statistical, and
operational blind spots BEFORE delivering initial findings.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from ..core.models import (
    ClaimRecord,
    CompletenessAssessment,
    ConsequenceChain,
    OmissionRecord,
    RequirementProbe,
    new_id,
)

# Generic domain-shape cues -> multidisciplinary lenses (NOT project-specific answers).
_LENS_DEFS: dict[str, dict[str, Any]] = {
    "commercial_unit_economics": {
        "role": "financial_modeller",
        "cues": ("affiliate", "referral", "partner", "commission", "pricing", "discount", "revenue", "subscription", "marketplace", "margin", "commercial", "monetis", "growth", "bundle", "tier"),
        "keywords": ("displacement", "cannibal", "margin", "contribution", "discount", "break-even", "counterfactual", "ltv", "renewal", "threshold", "tier", "unit economics"),
        "probes": [
            ("pricing_checkout", "What is the net retained contribution vs full-price direct sales after discounts, fees, tax, and displacement?", "High gross margins can hide net losses when discounts subsidise existing traffic.", "critical"),
            ("discovery_framing", "What non-commission alternatives (fixed fee, reimbursement, direct free sample) should be compared at equal reach?", "Commission programmes must beat cheaper, simpler alternatives.", "high"),
            ("payout_accounting", "What happens to minimum payout thresholds, unwithdrawable micro-balances, and closure liabilities?", "Low-ticket sales can create permanent small liabilities or broken partner incentives.", "high"),
            ("discovery_framing", "Is buyer demand recurring (evergreen LTV) or episodic/one-off (single-cohort)?", "Forecasting evergreen renewals in an episodic market severely overstates profit.", "high"),
        ],
    },
    "regulatory_legal_tax": {
        "role": "regulatory_assessor",
        "cues": ("uk", "affiliate", "referral", "partner", "commission", "email", "marketing", "data", "privacy", "pharmacy", "health", "clinical", "exam", "student", "platform", "payment", "sell", "tax", "vat", "legal", "compliance"),
        "keywords": ("vat", "tax", "hmrc", "asa", "cma", "disclosure", "pecr", "ico", "gdpr", "privacy", "terms", "contract", "seller", "regulator", "legal", "compliance"),
        "probes": [
            ("compliance_monitoring", "What advertising disclosure, brand monitoring, and breach-takedown duties apply?", "Brands remain legally accountable for partner promotion and undisclosed ads.", "critical"),
            ("eligibility_onboarding", "What direct-marketing consent/electronic-mail rules and buyer privacy limits govern partner outreach?", "Instigating partner emails/messages and exposing buyer data creates regulatory risk.", "critical"),
            ("pricing_checkout", "How do tax/VAT registration, mixed-product VAT rates, and inclusive/exclusive commission wording affect net economics?", "Treating every SKU or partner payout as one flat tax rate breaks financial models.", "critical"),
            ("eligibility_onboarding", "Are seller identity, prospective contract versioning, and consumer cancellation rights verified?", "Retrospective or unversioned terms invalidate enforceability.", "high"),
        ],
    },
    "partner_psychology_ethics": {
        "role": "commercial_strategist",
        "cues": ("affiliate", "referral", "partner", "commission", "creator", "student", "professional", "educator", "supervisor", "exam", "pharmacy", "health", "school", "university", "incentive"),
        "keywords": ("authority", "conflict", "coercion", "interest", "trust", "incentive", "bias", "ethics", "supervis", "assess", "prosocial", "recipient"),
        "probes": [
            ("eligibility_onboarding", "Could any promoter hold authority, assessment, employment, or procurement power over the buyer?", "Commission under power asymmetry creates coercion risk and regulatory/reputational veto.", "critical"),
            ("pricing_checkout", "Could visible commissions distort trust or trigger pressure to recommend higher-ticket options?", "Incentives change partner behaviour and can backfire with target learners/buyers.", "high"),
        ],
    },
    "fraud_abuse_controls": {
        "role": "security_analyst",
        "cues": ("affiliate", "referral", "commission", "discount", "code", "coupon", "payout", "refund", "chargeback", "marketplace", "bonus", "tier", "reward"),
        "keywords": ("fraud", "abuse", "gaming", "split", "refund", "chargeback", "reversal", "attribution", "cookie", "code override", "self-referral", "clawback"),
        "probes": [
            ("attribution_tracking", "How do link attribution, manual code override, expiry windows, and uncoded halo conversions behave?", "Last-click or code override lets late voucher capture displace genuine originators.", "high"),
            ("refunds_reversals", "How are partial refunds, late chargebacks, and reversals handled when a former partner holds zero balance?", "Unrecovered post-payout reversals become direct unpriced cash losses.", "critical"),
            ("pricing_checkout", "Can low-ticket order splitting, self-referrals, or coupon scraping game commission tiers?", "Tier cliffs create strong incentives to manufacture or split qualifying orders.", "high"),
        ],
    },
    "technical_payment_lifecycle": {
        "role": "technical_feasibility",
        "cues": ("platform", "affiliate", "referral", "payment", "payout", "checkout", "stripe", "webhook", "ledger", "database", "system", "software", "build", "architecture", "program", "programme"),
        "keywords": ("webhook", "livemode", "sandbox", "state machine", "monotonic", "idempoten", "race", "concurrency", "lock", "atomic", "ledger", "migration", "payout"),
        "probes": [
            ("payout_accounting", "How are test/live payment webhooks isolated, and are payout states strictly monotonic?", "Cross-mode webhooks or out-of-order events can corrupt balances or double-pay.", "critical"),
            ("payout_accounting", "How are concurrent withdrawals and ledger updates protected against race conditions and duplicate execution?", "Non-atomic balance checks permit double-withdrawal exploits under concurrent load.", "critical"),
            ("refunds_reversals", "Does the ledger preserve immutable audit history for reversed transfers and hold-window transitions?", "Silent overwrites destroy financial reconciliation and dispute evidence.", "high"),
        ],
    },
    "measurement_statistical_validity": {
        "role": "mathematical_auditor",
        "cues": ("pilot", "test", "experiment", "trial", "evaluate", "measure", "grow", "increase", "sustainable", "prove", "benchmark", "affiliate", "referral", "strategy", "pricing"),
        "keywords": ("power", "sample", "control", "randomis", "causal", "selection", "denominator", "censoring", "founder time", "overhead", "sensitivity"),
        "probes": [
            ("discovery_framing", "What sample size/statistical power is needed to distinguish real lift from noise and selection bias?", "Small pilots rarely have power to prove causal uplift and mislead rollout decisions.", "high"),
            ("discovery_framing", "Are founder time, support, monitoring, software, and accounting overhead priced into the denominator?", "Omitting founder/support hours turns losing channels artificially profitable.", "high"),
        ],
    },
    "operational_readiness": {
        "role": "adversarial_reviewer",
        "cues": ("launch", "rollout", "operate", "programme", "program", "platform", "exam", "peak", "support", "affiliate", "partner", "sustainable"),
        "keywords": ("capacity", "peak", "support", "dispute", "stop rule", "pause", "kill switch", "runbook", "monitoring", "owner"),
        "probes": [
            ("governance_stop_exit", "What operational capacity is required during peak windows, and what explicit stop/kill-switch rules pause the programme?", "An unmonitored channel during peak demand turns small compliance/fraud errors into major losses.", "high"),
        ],
    },
    "software_api_architecture": {
        "role": "technical_feasibility",
        "cues": ("api", "saas", "developer", "billing", "metering", "usage-based", "free-tier", "free tier", "multi-tenant", "rate limit", "analytics", "webhook"),
        "keywords": ("metering", "idempoten", "rate limit", "quota", "sybil", "noisy", "dunning", "grace", "overage", "bill shock", "rotation", "cogs", "grandfather", "reconcil"),
        "probes": [
            ("attribution_tracking", "How is usage metering made idempotent across retries, clock skew, and duplicate events?", "Non-idempotent metering causes double-billing or silent revenue leakage.", "critical"),
            ("pricing_checkout", "What burst overage caps, alerts, and pricing predictability controls prevent bill shock?", "Unbounded overages trigger chargebacks, churn, and reputational harm.", "high"),
            ("refunds_reversals", "How do failed-payment dunning, grace states, API key rotation, and downgrade limits behave?", "Abrupt cutoffs break paying integrations; missing cutoffs leak COGS.", "high"),
            ("governance_stop_exit", "How are free-tier sybil abuse, multi-tenant noisy neighbours, and legacy plan migrations isolated?", "Unbounded free tiers allow unbounded COGS drain and degrade paying tenants.", "critical"),
        ],
    },
}

PROACTIVE_CATEGORIES: tuple[str, ...] = (
    "essential_requirement",
    "foreseeable_omission",
    "evidence_supported_recommendation",
    "optional_improvement",
    "speculative_opportunity",
    "genuine_user_preference",
    "decision_requiring_authorisation",
)


def classify_proactive_finding(kind: str, *, severity: str = "moderate", requires_approval: bool = False) -> str:
    """Classify proactive discoveries into the 7 proportionate categories without bloating scope."""
    if requires_approval:
        return "decision_requiring_authorisation"
    if kind in PROACTIVE_CATEGORIES:
        return kind
    if severity == "critical":
        return "essential_requirement"
    if severity == "high":
        return "foreseeable_omission"
    if severity == "low":
        return "optional_improvement"
    return "evidence_supported_recommendation"

LIFECYCLE_STAGES: tuple[str, ...] = (
    "discovery_framing",
    "eligibility_onboarding",
    "attribution_tracking",
    "pricing_checkout",
    "refunds_reversals",
    "payout_accounting",
    "compliance_monitoring",
    "governance_stop_exit",
)

# Mechanism cues -> deterministic 1st/2nd/3rd-order consequence templates.
_CONSEQUENCE_TEMPLATES: tuple[tuple[tuple[str, ...], str, str, str, str, str, str], ...] = (
    (
        ("discount", "voucher", "coupon", "5%", "off"),
        "Buyer discount incentive",
        "Higher short-term checkout conversion among price-sensitive visitors.",
        "Direct full-price buyers seek discount codes before checkout, cannibalising baseline margin.",
        "Net contribution drops vs full-price direct baseline while attribution falsely credits vouchers for pre-existing demand.",
        "commercial_unit_economics",
        "Test zero-discount baseline first and measure net incremental cohort contribution.",
    ),
    (
        ("tier", "bonus", "10%", "15%", "commission"),
        "Tiered or escalating commission",
        "Stronger initial partner sign-up and promotion activity.",
        "Partners split low-ticket orders, push higher-ticket upgrades, or chase last-click code overrides.",
        "Compliance complaints, customer distrust, elevated refund/clawback rates, and unbudgeted tier liability spikes.",
        "fraud_abuse_controls",
        "Prefer flat verified rates with hold windows, explicit attribution rules, and conflict-of-interest vetoes.",
    ),
    (
        ("threshold", "£25", "minimum", "hold", "payout"),
        "Minimum payout threshold & hold window",
        "Fewer tiny payout transactions and protection against immediate refunds.",
        "Small/low-ticket partners accumulate stuck micro-balances and lose motivation; bursts stay trapped at opening tier.",
        "Accrued unwithdrawable balances become ongoing accounting/closure obligations and create late-reversal recovery gaps.",
        "technical_payment_lifecycle",
        "Disclose hold/threshold mechanics clearly, track closure liabilities, and price unrecovered reversals.",
    ),
    (
        ("professional", "educator", "supervisor", "assessor", "tutor", "teacher", "affiliate", "referral"),
        "Incentivised authority/educator promotion",
        "Rapid access to high-trust target cohorts.",
        "Learners may doubt impartiality or feel pressured to buy to avoid disadvantage.",
        "GPhC/institutional conflict-of-interest breaches, reputational damage, and loss of institutional partnerships.",
        "partner_psychology_ethics",
        "Prohibit per-sale commission under authority/assessment relationships; use disclosed fixed fees instead.",
    ),
    (
        ("pilot", "trial", "small", "test", "launch"),
        "Small capped pilot evaluation",
        "Bounded upfront financial exposure and fast operational feedback.",
        "Low sample size yields wide variance, censoring from hold windows, and tempting false positives/negatives.",
        "Premature rollout (or premature cancellation) based on statistically underpowered noise rather than causal lift.",
        "measurement_statistical_validity",
        "Classify small tests as operational feasibility only; compute required power before claiming causal uplift.",
    ),
)


def infer_multidisciplinary_lenses(objective: str, context: Optional[dict[str, Any]] = None) -> list[str]:
    """Infer all foreseeable specialist discipline lenses even from sparse prompts."""
    text = objective.lower()
    ctx = context or {}
    if ctx.get("jurisdiction"):
        text += f" {str(ctx['jurisdiction']).lower()}"
    lenses: list[str] = []
    for lens_name, spec in _LENS_DEFS.items():
        if any(cue in text for cue in spec["cues"]):
            lenses.append(lens_name)
    # Any commercial/incentive/partner programme implies regulatory, fraud, ethics, and technical checks.
    if "commercial_unit_economics" in lenses:
        for implied in ("regulatory_legal_tax", "fraud_abuse_controls", "measurement_statistical_validity"):
            if implied not in lenses:
                lenses.append(implied)
    return lenses


def roles_for_lenses(lenses: list[str]) -> list[str]:
    """Map inferred discipline lenses to unique provider-agnostic specialist roles."""
    roles: list[str] = []
    for lens in lenses:
        role = _LENS_DEFS.get(lens, {}).get("role")
        if role and role not in roles:
            roles.append(role)
    return roles


def discover_proactive_requirements(
    objective: str,
    lenses: Optional[list[str]] = None,
    *,
    max_probes_per_lens: int = 4,
) -> list[RequirementProbe]:
    """Generate structured foreseeable requirements across active lenses (capped against bloat)."""
    active_lenses = lenses if lenses is not None else infer_multidisciplinary_lenses(objective)
    probes: list[RequirementProbe] = []
    idx = 1
    for lens in active_lenses:
        spec = _LENS_DEFS.get(lens)
        if not spec:
            continue
        for stage, question, why, sev in spec["probes"][: max(1, max_probes_per_lens)]:
            probes.append(
                RequirementProbe(
                    probe_id=f"req_{idx:02d}",
                    discipline=lens,
                    lifecycle_stage=stage,
                    question=question,
                    why_it_matters=why,
                    severity=sev,
                    recommended_role=spec["role"],
                )
            )
            idx += 1
    return probes


def analyse_consequences(
    objective: str,
    claims: Optional[list[ClaimRecord]] = None,
    proposed_mechanisms: Optional[list[str]] = None,
) -> list[ConsequenceChain]:
    """Trace 1st-, 2nd-, and 3rd-order consequences for relevant mechanisms."""
    corpus_parts = [objective]
    if proposed_mechanisms:
        corpus_parts.extend(proposed_mechanisms)
    if claims:
        corpus_parts.extend(c.content for c in claims)
    corpus = " ".join(corpus_parts).lower()

    chains: list[ConsequenceChain] = []
    for cues, mech, first, second, third, disc, mit in _CONSEQUENCE_TEMPLATES:
        if any(cue in corpus for cue in cues):
            chains.append(
                ConsequenceChain(
                    chain_id=new_id("csq"),
                    mechanism=mech,
                    first_order=first,
                    second_order=second,
                    third_order=third,
                    discipline=disc,
                    mitigation=mit,
                    severity="high",
                )
            )
    return chains


def detect_omissions_and_assess_completeness(
    objective: str,
    claims: list[ClaimRecord],
    *,
    context: Optional[dict[str, Any]] = None,
    lenses: Optional[list[str]] = None,
    existing_roles: Optional[list[str]] = None,
) -> CompletenessAssessment:
    """Assess multidisciplinary and lifecycle completeness; emit actionable OmissionRecords."""
    active_lenses = lenses if lenses is not None else infer_multidisciplinary_lenses(objective, context)
    requirements = discover_proactive_requirements(objective, active_lenses)
    consequences = analyse_consequences(objective, claims)
    claim_text = " ".join(c.content.lower() for c in claims)

    covered_lenses: list[str] = []
    missing_lenses: list[str] = []
    omissions: list[OmissionRecord] = []
    covered_stages: set[str] = set()

    for lens in active_lenses:
        spec = _LENS_DEFS.get(lens, {})
        kws = spec.get("keywords", ())
        hits = sum(1 for kw in kws if kw in claim_text)
        if hits >= 1:
            covered_lenses.append(lens)
        else:
            missing_lenses.append(lens)
            lens_reqs = [r for r in requirements if r.discipline == lens]
            top_req = lens_reqs[0] if lens_reqs else None
            omissions.append(
                OmissionRecord(
                    omission_id=new_id("om"),
                    discipline=lens,
                    lifecycle_stage=top_req.lifecycle_stage if top_req else "discovery_framing",
                    description=f"No substantive claim or evidence covers discipline '{lens}'.",
                    severity="high",
                    recommended_role=spec.get("role", "primary_investigator"),
                    reopen_prompt=(
                        f"Investigate omitted discipline '{lens}': "
                        + (top_req.question if top_req else f"Identify foreseeable risks and requirements for {lens}.")
                    ),
                )
            )

    for req in requirements:
        kws = _LENS_DEFS.get(req.discipline, {}).get("keywords", ())
        q_tokens = {t for t in re.findall(r"[a-z]{5,}", req.question.lower())}
        if any(kw in claim_text for kw in kws) and len(q_tokens & set(re.findall(r"[a-z]{5,}", claim_text))) >= 1:
            req.covered = True
            covered_stages.add(req.lifecycle_stage)

    missing_stages = [s for s in LIFECYCLE_STAGES if s not in covered_stages]
    coverage = (len(covered_lenses) / len(active_lenses)) if active_lenses else 1.0

    # Also check if assigned roles cover inferred lenses when claims are not yet populated.
    if existing_roles and not claims:
        role_set = set(existing_roles)
        for lens in active_lenses:
            req_role = _LENS_DEFS.get(lens, {}).get("role")
            if req_role and req_role not in role_set:
                omissions.append(
                    OmissionRecord(
                        omission_id=new_id("om"),
                        discipline=lens,
                        lifecycle_stage="discovery_framing",
                        description=f"Planned team lacks role '{req_role}' for inferred discipline '{lens}'.",
                        severity="high",
                        recommended_role=req_role,
                        reopen_prompt=f"Add role '{req_role}' to cover '{lens}' before executing research.",
                    )
                )

    return CompletenessAssessment(
        inferred_lenses=active_lenses,
        covered_lenses=covered_lenses,
        missing_lenses=missing_lenses,
        lifecycle_stages_checked=list(LIFECYCLE_STAGES),
        missing_lifecycle_stages=missing_stages,
        coverage_ratio=round(coverage, 3),
        requirements=requirements,
        consequences=consequences,
        omissions=omissions,
    )
