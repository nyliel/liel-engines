"""Dependency graph, cycle detection, targeted invalidation, and exhausted-source tracking (Section 18)."""

from __future__ import annotations

from collections import deque
from typing import Any

from ..core.models import utc_now_iso
from ..core.state import StateStore


class DependencyCycleError(ValueError):
    """Raised when adding a dependency edge would create a cycle."""


class DependencyGraph:
    """Directed acyclic graph mapping assumptions/sources -> claims -> calculations -> conclusions."""

    def __init__(self, state_store: StateStore, run_id: str) -> None:
        self.state_store = state_store
        self.run_id = run_id

    def add_edge(self, upstream_id: str, downstream_id: str, relation: str = "supports") -> None:
        if upstream_id == downstream_id:
            raise DependencyCycleError(f"Self-dependency cycle detected on '{upstream_id}'.")
        if self._creates_cycle(upstream_id, downstream_id):
            raise DependencyCycleError(
                f"Adding edge {upstream_id} -> {downstream_id} would create a dependency cycle."
            )
        with self.state_store.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO dependency_edges (run_id, upstream_id, downstream_id, relation) VALUES (?, ?, ?, ?)",
                (self.run_id, upstream_id, downstream_id, relation),
            )

    def _adjacency(self) -> dict[str, list[str]]:
        with self.state_store._lock:
            rows = self.state_store._conn.execute(
                "SELECT upstream_id, downstream_id FROM dependency_edges WHERE run_id = ?",
                (self.run_id,),
            ).fetchall()
        adj: dict[str, list[str]] = {}
        for r in rows:
            adj.setdefault(r["upstream_id"], []).append(r["downstream_id"])
        return adj

    def _creates_cycle(self, upstream_id: str, downstream_id: str) -> bool:
        adj = self._adjacency()
        # If upstream is reachable from downstream, adding upstream -> downstream closes a cycle.
        visited: set[str] = set()
        queue: deque[str] = deque([downstream_id])
        while queue:
            node = queue.popleft()
            if node == upstream_id:
                return True
            if node in visited:
                continue
            visited.add(node)
            for nxt in adj.get(node, []):
                if nxt not in visited:
                    queue.append(nxt)
        return False

    def detect_cycles(self) -> list[str]:
        """Return nodes participating in any cycle (Kahn's algorithm)."""
        adj = self._adjacency()
        nodes: set[str] = set(adj.keys())
        indeg: dict[str, int] = {}
        for u, vs in adj.items():
            indeg.setdefault(u, 0)
            for v in vs:
                nodes.add(v)
                indeg[v] = indeg.get(v, 0) + 1
        q = deque([n for n in nodes if indeg.get(n, 0) == 0])
        seen = 0
        while q:
            u = q.popleft()
            seen += 1
            for v in adj.get(u, []):
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)
        if seen == len(nodes):
            return []
        return sorted([n for n in nodes if indeg.get(n, 0) > 0])

    def downstream_nodes(self, root_id: str) -> list[str]:
        """BFS returning all nodes transitively dependent on root_id (excluding root_id)."""
        adj = self._adjacency()
        visited: set[str] = set()
        ordered: list[str] = []
        queue: deque[str] = deque(adj.get(root_id, []))
        while queue:
            node = queue.popleft()
            if node in visited:
                continue
            visited.add(node)
            ordered.append(node)
            for nxt in adj.get(node, []):
                if nxt not in visited:
                    queue.append(nxt)
        return ordered

    def invalidate_node(self, node_id: str, reason: str, actor: str = "dependency_graph") -> dict[str, Any]:
        """Invalidate ONLY downstream dependent claims/tasks; leave unrelated branches untouched."""
        affected = self.downstream_nodes(node_id)
        now = utc_now_iso()
        invalidated_claims: list[str] = []
        invalidated_tasks: list[str] = []
        with self.state_store.transaction() as conn:
            conn.execute(
                "INSERT INTO correction_history (run_id, node_id, previous_state, new_state, reason, actor, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.run_id, node_id, "active", "changed_or_invalidated", reason, actor, now),
            )
            for target in affected:
                row_c = conn.execute(
                    "SELECT status, payload_json FROM claims WHERE claim_id = ? AND run_id = ?",
                    (target, self.run_id),
                ).fetchone()
                if row_c:
                    import json as _json
                    prev = row_c["status"]
                    payload = _json.loads(row_c["payload_json"])
                    payload["status"] = "unverified"
                    payload["updated_at"] = now
                    conn.execute(
                        "UPDATE claims SET status = 'unverified', payload_json = ?, updated_at = ? WHERE claim_id = ? AND run_id = ?",
                        (_json.dumps(payload), now, target, self.run_id),
                    )
                    conn.execute(
                        "INSERT INTO correction_history (run_id, node_id, previous_state, new_state, reason, actor, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (self.run_id, target, prev, "invalidated_recheck_required", f"Upstream '{node_id}' changed: {reason}", actor, now),
                    )
                    invalidated_claims.append(target)
                row_t = conn.execute(
                    "SELECT status FROM tasks WHERE task_id = ? AND run_id = ?",
                    (target, self.run_id),
                ).fetchone()
                if row_t:
                    prev_t = row_t["status"]
                    conn.execute(
                        "UPDATE tasks SET status = 'invalidated', updated_at = ? WHERE task_id = ? AND run_id = ?",
                        (now, target, self.run_id),
                    )
                    conn.execute(
                        "INSERT INTO correction_history (run_id, node_id, previous_state, new_state, reason, actor, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (self.run_id, target, prev_t, "invalidated", f"Upstream '{node_id}' changed: {reason}", actor, now),
                    )
                    invalidated_tasks.append(target)
        return {
            "root_id": node_id,
            "affected_nodes": affected,
            "invalidated_claims": invalidated_claims,
            "invalidated_tasks": invalidated_tasks,
            "reason": reason,
        }

    def mark_source_exhausted(self, source_id: str, reason: str, new_info_available: bool = False) -> None:
        with self.state_store.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO exhausted_sources (run_id, source_id, reason, new_info_available, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (self.run_id, source_id, reason, 1 if new_info_available else 0, utc_now_iso()),
            )

    def should_skip_exhausted_source(self, source_id: str) -> bool:
        with self.state_store._lock:
            row = self.state_store._conn.execute(
                "SELECT new_info_available FROM exhausted_sources WHERE run_id = ? AND source_id = ?",
                (self.run_id, source_id),
            ).fetchone()
        if not row:
            return False
        return not bool(row["new_info_available"])
