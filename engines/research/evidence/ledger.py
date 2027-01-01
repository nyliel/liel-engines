"""Claim-level Evidence Intelligence Engine (Section 14)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Optional

from ..core.invariants import assert_calibrated_certainty, assert_no_forced_consensus_or_majority_only
from ..core.models import ClaimRecord, ClaimStatus, SourceRecord, utc_now_iso
from ..core.state import StateStore

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "can", "will", "into", "than", "then",
    "they", "their", "about", "there", "which", "would", "could", "should",
    "been", "more", "most", "some", "such", "only", "also", "over", "under",
}

_NEGATION_WORDS = {"no", "not", "never", "none", "cannot", "fails", "fail", "reject", "rejected", "decreases", "lower", "worse", "loss"}
_POSITIVE_WORDS = {"yes", "increases", "higher", "better", "profit", "profitable", "improves", "approved", "verified", "gain"}
_HEDGED_WORDS = {"may", "might", "could", "sometimes", "preliminary", "uncertain", "suggests", "limited", "pilot", "associat", "correlat"}
_ABSOLUTE_WORDS = {"always", "proves", "proven", "guarantees", "guaranteed", "certain", "definitely", "causes", "every"}


def _content_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9£$%.]+", text.lower()) if len(t) >= 3 and t not in _STOPWORDS}


def _extract_numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))


def _parse_iso_date(date_str: Optional[str]) -> Optional[datetime]:
    if not date_str:
        return None
    s = date_str.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


class EvidenceLedger:
    """Manages sources, claims, substantiation, independence, freshness, and jurisdiction checks."""

    def __init__(self, state_store: StateStore, run_id: str) -> None:
        self.state_store = state_store
        self.run_id = run_id

    def add_source(self, source: SourceRecord) -> None:
        with self.state_store.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sources (source_id, run_id, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (source.source_id, self.run_id, json.dumps(asdict(source)), utc_now_iso()),
            )

    def get_source(self, source_id: str) -> Optional[SourceRecord]:
        with self.state_store._lock:
            row = self.state_store._conn.execute(
                "SELECT payload_json FROM sources WHERE source_id = ? AND run_id = ?",
                (source_id, self.run_id),
            ).fetchone()
        if not row:
            return None
        return SourceRecord(**json.loads(row["payload_json"]))

    def list_sources(self) -> list[SourceRecord]:
        with self.state_store._lock:
            rows = self.state_store._conn.execute(
                "SELECT payload_json FROM sources WHERE run_id = ?",
                (self.run_id,),
            ).fetchall()
        return [SourceRecord(**json.loads(r["payload_json"])) for r in rows]

    def add_claim(self, claim: ClaimRecord) -> None:
        assert_calibrated_certainty(claim.confidence_value, claim.confidence_calibration_basis)
        payload = asdict(claim)
        payload["status"] = claim.status.value
        with self.state_store.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO claims (claim_id, run_id, status, payload_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (claim.claim_id, self.run_id, claim.status.value, json.dumps(payload), claim.created_at, utc_now_iso()),
            )
            for sid in claim.supporting_source_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO claim_sources (claim_id, source_id, relation) VALUES (?, ?, 'supports')",
                    (claim.claim_id, sid),
                )
            for sid in claim.contradictory_source_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO claim_sources (claim_id, source_id, relation) VALUES (?, ?, 'contradicts')",
                    (claim.claim_id, sid),
                )

    def get_claim(self, claim_id: str) -> Optional[ClaimRecord]:
        with self.state_store._lock:
            row = self.state_store._conn.execute(
                "SELECT payload_json FROM claims WHERE claim_id = ? AND run_id = ?",
                (claim_id, self.run_id),
            ).fetchone()
        if not row:
            return None
        data = json.loads(row["payload_json"])
        data["status"] = ClaimStatus(data["status"])
        return ClaimRecord(**data)

    def list_claims(self) -> list[ClaimRecord]:
        with self.state_store._lock:
            rows = self.state_store._conn.execute(
                "SELECT payload_json FROM claims WHERE run_id = ? ORDER BY created_at ASC",
                (self.run_id,),
            ).fetchall()
        out: list[ClaimRecord] = []
        for r in rows:
            data = json.loads(r["payload_json"])
            data["status"] = ClaimStatus(data["status"])
            out.append(ClaimRecord(**data))
        return out

    def update_claim_status(self, claim_id: str, new_status: ClaimStatus, reason: str, actor: str = "evidence_ledger") -> None:
        claim = self.get_claim(claim_id)
        if not claim:
            return
        prev = claim.status.value
        claim.status = new_status
        claim.updated_at = utc_now_iso()
        self.add_claim(claim)
        with self.state_store.transaction() as conn:
            conn.execute(
                "INSERT INTO correction_history (run_id, node_id, previous_state, new_state, reason, actor, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.run_id, claim_id, prev, new_status.value, reason, actor, utc_now_iso()),
            )

    def count_independent_sources(self, source_ids: list[str]) -> tuple[int, list[str]]:
        """Detect shared underlying primary sources so repetition is not mistaken for independence."""
        roots: set[str] = set()
        warnings: list[str] = []
        seen_excerpts: dict[str, str] = {}
        for sid in source_ids:
            src = self.get_source(sid)
            if not src or not src.exists_verified:
                continue
            root = src.underlying_source_id or src.source_id
            if root in roots:
                warnings.append(f"Source '{sid}' shares underlying origin '{root}' with another source.")
            norm_ex = " ".join(src.excerpt.lower().split())
            if norm_ex and len(norm_ex) > 30:
                if norm_ex in seen_excerpts:
                    warnings.append(f"Source '{sid}' duplicates passage from '{seen_excerpts[norm_ex]}'.")
                    root = seen_excerpts[norm_ex]
                else:
                    seen_excerpts[norm_ex] = root
            roots.add(root)
        return len(roots), warnings

    def verify_substantiation(self, claim: ClaimRecord, source: SourceRecord) -> tuple[bool, str]:
        """Check whether a real source passage actually supports the claim (not just exists)."""
        if not source.exists_verified:
            return False, f"Source '{source.source_id}' failed existence verification (possible fabricated citation)."
        passage = source.excerpt or claim.relevant_passage
        if not passage.strip():
            return False, f"Source '{source.source_id}' has no supporting passage excerpt to verify against."

        c_tokens = _content_tokens(claim.content)
        p_tokens = _content_tokens(passage)
        overlap = len(c_tokens & p_tokens) / max(1, len(c_tokens))

        c_nums = _extract_numbers(claim.content)
        p_nums = _extract_numbers(passage)
        missing_nums = c_nums - p_nums
        if c_nums and missing_nums:
            return False, f"Numeric mismatch: claim asserts {sorted(missing_nums)} not present in source passage."

        c_neg = bool(_content_tokens(claim.content) & _NEGATION_WORDS)
        p_neg = bool(_content_tokens(passage) & _NEGATION_WORDS)
        c_pos = bool(_content_tokens(claim.content) & _POSITIVE_WORDS)
        p_pos = bool(_content_tokens(passage) & _POSITIVE_WORDS)
        if (c_neg and p_pos and not p_neg) or (c_pos and p_neg and not p_pos):
            return False, "Polarity contradiction: claim conclusion reverses direction stated in cited passage."

        # Overclaim / qualifier loss check: hedged source overstated as absolute claim.
        p_hedged = any(w in passage.lower() for w in _HEDGED_WORDS)
        c_absolute = any(w in claim.content.lower() for w in _ABSOLUTE_WORDS)
        if p_hedged and c_absolute:
            return False, "Qualifier overclaim: hedged source language overstated as absolute/causal claim."

        if overlap < 0.22:
            return False, f"Low topical overlap ({overlap:.0%}) between claim and cited passage."
        return True, f"Substantiated (overlap={overlap:.0%})."

    def verify_claim(
        self,
        claim_id: str,
        *,
        expected_jurisdiction: Optional[str] = None,
        freshness_ttl_days: int = 180,
        reference_date: Optional[datetime] = None,
        semantic_verifier: Optional[Any] = None,
        consequential: bool = False,
    ) -> dict[str, Any]:
        """Run two-stage verification: Stage 1 deterministic checks + optional Stage 2 semantic verifier."""
        claim = self.get_claim(claim_id)
        if not claim:
            raise KeyError(f"Claim '{claim_id}' not found.")

        now = reference_date or datetime.now(timezone.utc)
        issues: list[str] = []
        fabricated: list[str] = []
        substantiated_sources: list[str] = []
        stale_sources: list[str] = []
        jurisdiction_mismatches: list[str] = []

        if not claim.supporting_source_ids:
            issues.append("No supporting sources attached.")
            # Anti-majority-agreement rule (INV-10): multiple models agreeing without evidence cannot verify.
            if len(set(claim.proposed_by)) >= 2:
                issues.append("Multiple models agreed without primary evidence; blocked from VERIFIED status (INV-10).")
                self.update_claim_status(claim_id, ClaimStatus.UNVERIFIED, "Model agreement without independent evidence")
            else:
                self.update_claim_status(claim_id, ClaimStatus.EVIDENCE_LIMITED, "No supporting sources")
            return {
                "claim_id": claim_id,
                "status": self.get_claim(claim_id).status.value,
                "independent_sources": 0,
                "fabricated_citations": fabricated,
                "issues": issues,
            }

        for sid in claim.supporting_source_ids:
            src = self.get_source(sid)
            if src is None or not src.exists_verified:
                fabricated.append(sid)
                issues.append(f"Source '{sid}' does not exist or failed verification.")
                continue
            ok, msg = self.verify_substantiation(claim, src)
            if ok:
                substantiated_sources.append(sid)
            else:
                issues.append(f"{sid}: {msg}")

            # Freshness check
            dt = _parse_iso_date(src.effective_date or src.publication_date)
            if dt and (now - dt).days > freshness_ttl_days:
                stale_sources.append(sid)
                issues.append(f"Source '{sid}' is stale ({(now - dt).days} days old > TTL {freshness_ttl_days} days).")

            # Jurisdiction check
            if expected_jurisdiction and src.jurisdiction:
                if src.jurisdiction.upper() != expected_jurisdiction.upper() and src.jurisdiction.upper() != "GLOBAL":
                    jurisdiction_mismatches.append(sid)
                    issues.append(f"Jurisdiction mismatch: source '{sid}' is {src.jurisdiction}, expected {expected_jurisdiction}.")

        indep_count, indep_warnings = self.count_independent_sources(substantiated_sources)
        issues.extend(indep_warnings)

        # Stage 2: Optional semantic/contextual verification (prevents lexical-only false verification)
        verification_depth = "lexical_heuristic_only"
        semantic_verdicts: list[str] = []
        if semantic_verifier is not None and substantiated_sources:
            from ..security.sanitizer import wrap_untrusted_evidence
            for sid in list(substantiated_sources):
                src = self.get_source(sid)
                if not src:
                    continue
                wrapped, _ = wrap_untrusted_evidence(src.source_id, src.excerpt)
                sv = semantic_verifier(claim, wrapped)
                verdict = str((sv or {}).get("verdict", "does_not_support"))
                semantic_verdicts.append(verdict)
                if verdict in ("contradicts", "does_not_support"):
                    substantiated_sources.remove(sid)
                    issues.append(f"Semantic check rejected '{sid}': {sv.get('rationale', verdict)}")
                elif verdict == "partially_supports":
                    issues.append(f"Semantic check qualified '{sid}': {sv.get('rationale', 'partial support')}")
            verification_depth = "semantic_verified"

        if fabricated:
            new_status = ClaimStatus.UNVERIFIED
        elif claim.contradictory_source_ids:
            new_status = ClaimStatus.DISPUTED
        elif jurisdiction_mismatches or stale_sources:
            new_status = ClaimStatus.PARTIALLY_SUPPORTED
        elif substantiated_sources and consequential and verification_depth != "semantic_verified":
            issues.append("Lexical heuristic only; semantic verification pending for consequential claim.")
            new_status = ClaimStatus.PARTIALLY_SUPPORTED
        elif substantiated_sources and not issues:
            new_status = ClaimStatus.VERIFIED
        elif substantiated_sources:
            new_status = ClaimStatus.PARTIALLY_SUPPORTED
        else:
            new_status = ClaimStatus.UNVERIFIED

        self.update_claim_status(
            claim_id,
            new_status,
            "; ".join(issues) if issues else "All source checks passed",
        )
        return {
            "claim_id": claim_id,
            "status": new_status.value,
            "verification_depth": verification_depth,
            "semantic_verdicts": semantic_verdicts,
            "substantiated_sources": substantiated_sources,
            "independent_sources": indep_count,
            "fabricated_citations": fabricated,
            "stale_sources": stale_sources,
            "jurisdiction_mismatches": jurisdiction_mismatches,
            "issues": issues,
        }

    def check_majority_consensus_trap(self) -> list[str]:
        """Flag claims where >=2 models agree but no substantiated independent evidence backs them."""
        flagged: list[str] = []
        for c in self.list_claims():
            if len(set(c.proposed_by)) >= 2 and c.status in {ClaimStatus.UNVERIFIED, ClaimStatus.EVIDENCE_LIMITED, ClaimStatus.ASSUMED}:
                flagged.append(c.claim_id)
        return flagged
