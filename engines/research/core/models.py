"""Core data models and enums for Liel Research Engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum, IntEnum
from typing import Any, Optional
import uuid


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    """Generate a compact unique identifier with a readable prefix."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class IntensityLevel(IntEnum):
    """Adaptive research intensity levels (Section 7)."""

    BYPASS = 0
    RAPID = 1
    STANDARD = 2
    DEEP = 3
    EXHAUSTIVE = 4

    @property
    def label(self) -> str:
        return {
            0: "Bypass",
            1: "Rapid",
            2: "Standard",
            3: "Deep",
            4: "Exhaustive",
        }[int(self)]


class RunStatus(str, Enum):
    """Lifecycle states of a research run (Section 24)."""

    QUEUED = "queued"
    RUNNING = "running"
    PAUSE_REQUESTED = "pause_requested"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"
    AWAITING_USER_DECISION = "awaiting_user_decision"


class TaskStatus(str, Enum):
    """Execution states of an individual research task."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INVALIDATED = "invalidated"
    SKIPPED = "skipped"


class CompletionState(str, Enum):
    """Honest completion outcomes (Section 17)."""

    VERIFIED_CONCLUSION = "verified_conclusion"
    CONDITIONAL_CONCLUSION = "conditional_conclusion"
    EVIDENCE_LIMITED_CONCLUSION = "evidence_limited_conclusion"
    UNRESOLVED_DISAGREEMENT = "unresolved_disagreement"
    RESOURCE_LIMITED_COMPLETION = "resource_limited_completion"
    AWAITING_USER_DECISION = "awaiting_user_decision"
    CANCELLED = "cancelled"
    FAILED_SAFELY = "failed_safely"


class ClaimStatus(str, Enum):
    """Claim verification statuses (Section 14)."""

    VERIFIED = "verified"
    PARTIALLY_SUPPORTED = "partially_supported"
    INFERRED = "inferred"
    MODELLED = "modelled"
    ASSUMED = "assumed"
    DISPUTED = "disputed"
    UNVERIFIED = "unverified"
    REFUTED = "refuted"
    EVIDENCE_LIMITED = "evidence_limited"


class CapabilityProvenance(str, Enum):
    """Origin of capability or benchmark metadata (Section 8)."""

    PROVIDER_REPORTED = "provider_reported"
    INDEPENDENT_BENCHMARK = "independent_benchmark"
    LOCALLY_MEASURED = "locally_measured"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class MemoryScope(str, Enum):
    """Three-scope research archive isolation (Section 20)."""

    ASSIGNMENT = "assignment"
    PROJECT = "project"
    GLOBAL_METHODOLOGICAL = "global_methodological"


class ExecutionMode(str, Enum):
    """Distinguishes genuine provider calls from simulated runs."""

    LIVE_CLI = "live_cli"
    LIVE_ORCA = "live_orca"
    SIMULATED = "simulated"


class DataClassification(str, Enum):
    """Sensitivity tier controlling provider data-sharing policies."""

    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    SECRET = "secret"


@dataclass
class ResourcePolicy:
    """Default resource allocation and spend boundaries (Section 10)."""

    intelligence_first: bool = True
    efficiency_optimisation: bool = True
    paid_api_fallback: bool = False
    authorised_additional_spend_gbp: float = 0.0
    reuse_enabled: bool = True
    adaptive_reasoning: bool = True
    max_concurrency: int = 3
    max_tasks: int = 16
    max_iterations: int = 3
    max_wall_seconds: float = 600.0
    max_resource_units: float = 100.0
    material_quality_margin: float = 2.0
    freshness_ttl_days: int = 180
    allowed_providers: tuple[str, ...] = ("codex", "claude", "gemini", "orca", "simulator")

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["allowed_providers"] = list(self.allowed_providers)
        return d


@dataclass
class ClarificationNode:
    """Dependency-ordered decision question (adapted from grilling)."""

    question_id: str
    title: str
    body: str
    recommended_answer: str
    depends_on: list[str] = field(default_factory=list)
    answer: Optional[str] = None
    is_fact_resolvable: bool = False
    resolved_fact: Optional[str] = None
    blocking: bool = True


@dataclass
class ScopeChangeProposal:
    """Recorded request when discoveries require changing contract scope."""

    proposal_id: str
    run_id: str
    from_version: int
    proposed_addition: str
    rationale: str
    material: bool = True
    approved: Optional[bool] = None
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class SuitabilityAssessment:
    """Result of evaluating whether and how deeply to research a request."""

    objective: str
    intensity: IntensityLevel
    bypass: bool
    complexity_score: float
    uncertainty_score: float
    stakes_score: float
    reversibility_score: float
    specialist_domains: list[str] = field(default_factory=list)
    rationale: str = ""
    recommended_roles: list[str] = field(default_factory=list)
    estimated_tasks: int = 0
    estimated_resource_units: float = 0.0
    requires_clarification: bool = False
    clarification_frontier: list[ClarificationNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["intensity"] = int(self.intensity)
        d["intensity_label"] = self.intensity.label
        return d


@dataclass
class ResearchContract:
    """Versioned contract defining what a research run must satisfy (Section 6)."""

    contract_id: str
    run_id: str
    version: int
    objective: str
    scope: list[str]
    constraints: list[str]
    deliverables: list[str]
    acceptance_criteria: list[str]
    exclusions: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    evidence_standards: list[str] = field(default_factory=list)
    resource_boundaries: dict[str, Any] = field(default_factory=dict)
    project_context: str = "default"
    data_classification: DataClassification = DataClassification.INTERNAL
    assurance_level: IntensityLevel = IntensityLevel.STANDARD
    jurisdiction: Optional[str] = None
    approved_by_user: bool = False
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["data_classification"] = self.data_classification.value
        d["assurance_level"] = int(self.assurance_level)
        return d


@dataclass
class TaskSpec:
    """Single unit of work assigned to a role and dynamically routed model."""

    task_id: str
    run_id: str
    role_id: str
    title: str
    prompt: str
    idempotency_key: str
    provider: str = ""
    model_id: str = ""
    reasoning_effort: str = "medium"
    depends_on: list[str] = field(default_factory=list)
    blind_isolation: bool = True
    estimated_units: float = 5.0
    max_retries: int = 2
    status: TaskStatus = TaskStatus.QUEUED
    progress_percent: Optional[float] = None
    execution_mode: ExecutionMode = ExecutionMode.SIMULATED
    error: Optional[str] = None
    result: Optional[dict[str, Any]] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class BudgetReservation:
    """Atomic resource reservation held before task dispatch."""

    reservation_id: str
    run_id: str
    task_id: str
    provider: str
    reserved_units: float
    committed_units: float = 0.0
    status: str = "reserved"  # reserved | committed | released
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class SourceRecord:
    """Tracked evidence source with applicability and independence metadata."""

    source_id: str
    title: str
    url_or_path: str
    source_type: str  # primary_official | peer_reviewed | repo_source | vendor_docs | secondary | dataset | internal_archive
    publication_date: Optional[str] = None
    effective_date: Optional[str] = None
    retrieved_at: str = field(default_factory=utc_now_iso)
    jurisdiction: Optional[str] = None
    population: Optional[str] = None
    methodological_quality: str = "moderate"  # high | moderate | low | unknown
    excerpt: str = ""
    underlying_source_id: Optional[str] = None
    exists_verified: bool = False  # Fail closed until source existence is explicitly verified
    trust_level: str = "untrusted"  # untrusted | verified_primary | internal_verified
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClaimRecord:
    """Claim-level evidence record (Section 14)."""

    claim_id: str
    run_id: str
    content: str
    supporting_source_ids: list[str] = field(default_factory=list)
    contradictory_source_ids: list[str] = field(default_factory=list)
    relevant_passage: str = ""
    applicability_notes: str = ""
    jurisdiction: Optional[str] = None
    population: Optional[str] = None
    dependencies: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    status: ClaimStatus = ClaimStatus.UNVERIFIED
    limitations: list[str] = field(default_factory=list)
    proposed_by: list[str] = field(default_factory=list)  # agent/model identifiers
    confidence_value: Optional[float] = None
    confidence_calibration_basis: Optional[str] = None
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)


@dataclass
class AssumptionRecord:
    """Explicit tracked assumption wired into the dependency graph."""

    assumption_id: str
    run_id: str
    statement: str
    basis: str
    risk_level: str = "moderate"  # low | moderate | high | critical
    active: bool = True
    value: Optional[Any] = None
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class ContradictionRecord:
    """Tracked contradiction or unresolved legitimate dissent."""

    contradiction_id: str
    run_id: str
    topic: str
    claim_ids: list[str]
    positions: list[dict[str, str]]
    severity: str = "moderate"  # low | moderate | high | critical
    resolved: bool = False
    resolution_note: str = ""
    preserved_as_dissent: bool = False
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class ObjectionRecord:
    """Adversarial objection raised against methodology, assumptions, or claims."""

    objection_id: str
    run_id: str
    target_id: str
    target_type: str  # methodology | assumption | claim | calculation | conclusion
    category: str
    severity: str  # low | moderate | high | critical
    argument: str
    evidence_hint: str = ""
    material: bool = True
    status: str = "open"  # open | accepted_fixed | rejected_substantiated | unresolved_dissent
    raised_by: str = "adversarial_reviewer"
    resolution_note: str = ""


@dataclass
class AcceptanceCheckResult:
    """Single item in the 12-point Section 37 Research Acceptance Gate."""

    check_id: int
    question: str
    passed: bool
    evidence: str


@dataclass
class AuditVerdict:
    """Independent assurance output (Section 19 & Section 37)."""

    verdict_id: str
    run_id: str
    auditor_id: str
    depth: int
    passed: bool
    completion_state: CompletionState
    checks: list[AcceptanceCheckResult]
    defects: list[str] = field(default_factory=list)
    preserved_dissent: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    execution_mode: ExecutionMode = ExecutionMode.SIMULATED
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class ProgressSnapshot:
    """Honest measurable progress state (never fabricates percentages)."""

    stage_name: str
    percent: Optional[float]  # None => indeterminate
    completed_milestones: int
    total_milestones: int
    basis: str = "milestone_count"  # milestone_count | indeterminate


@dataclass
class RequirementProbe:
    """Proactively discovered requirement across a discipline and lifecycle stage."""

    probe_id: str
    discipline: str
    lifecycle_stage: str
    question: str
    why_it_matters: str
    severity: str = "high"  # low | moderate | high | critical
    recommended_role: str = "primary_investigator"
    covered: bool = False


@dataclass
class ConsequenceChain:
    """First-, second-, and third-order consequence analysis."""

    chain_id: str
    mechanism: str
    first_order: str
    second_order: str
    third_order: str
    discipline: str = "commercial_unit_economics"
    mitigation: str = ""
    severity: str = "high"


@dataclass
class OmissionRecord:
    """Detected omission or blind spot identified before delivery."""

    omission_id: str
    discipline: str
    lifecycle_stage: str
    description: str
    severity: str  # low | moderate | high | critical
    recommended_role: str
    reopen_prompt: str
    resolved: bool = False


@dataclass
class CompletenessAssessment:
    """Recursive system completeness snapshot against inferred multidisciplinary lenses."""

    inferred_lenses: list[str]
    covered_lenses: list[str]
    missing_lenses: list[str]
    lifecycle_stages_checked: list[str]
    missing_lifecycle_stages: list[str]
    coverage_ratio: float
    requirements: list[RequirementProbe] = field(default_factory=list)
    consequences: list[ConsequenceChain] = field(default_factory=list)
    omissions: list[OmissionRecord] = field(default_factory=list)

    @property
    def has_critical_omissions(self) -> bool:
        return any((not o.resolved) and o.severity in ("high", "critical") for o in self.omissions)


@dataclass
class UserOmissionEvent:
    """User-identified gap recorded for Loop B learning (strictly separates new preferences)."""

    omission_id: str
    run_id: str
    project: str
    description: str
    discipline: str
    classification: str  # foreseeable_omission | new_user_preference
    missing_lens: str = ""
    root_cause: str = ""
    proposal_id: Optional[str] = None
    created_at: str = field(default_factory=utc_now_iso)
