# Liel Research Engine

Use this engine to check whether cited passages support a specific claim. The method separates how much investigation a question deserves from how well a particular answer is supported. Model agreement alone adds no sources.

From the root on Python 3.11+ with SQLite, run `python liel.py research examples/research.json`. The standard library is sufficient.

## Path through the engine

1. [Request assessment](core/contract.py) assigns an intensity and recommends roles using the objective and domain cues. The recommendation does not launch an agent.
2. [StateStore](core/state.py) creates an in-memory run. [Records](core/models.py) distinguish claims from sources.
3. The [ledger](evidence/ledger.py) checks existence flags, dates, duplicate passages, numeric support, qualifiers and word overlap. It returns the status, issues, supporting IDs and verification depth.
4. The example handoff accepts only a verified result with no issues. A reviewer must still consider relevance and reliability.

## Configure a review

Copy the [sample](../../examples/research.json). Set objective and claim independently. Supply as_of and each publication_date in YYYY-MM-DD form and ttl_days as the maximum acceptable age. Each source needs a unique source_id, title, url_or_path, source_type and excerpt. Set exists_verified only after checking the original. Use underlying_source_id to identify shared provenance. The fixture is synthetic.

Change ttl_days to 1 to see the stale source. Change 24 to 25 in the claim alone to see a numeric mismatch. An empty source list yields evidence_limited. The tool does not retrieve sources or establish truth. Lexical checks can miss negation, context or misleading combinations of facts.

## Extension points

The Python library also contains a dependency graph and assurance evaluator. These experimental modules sit outside the CLI. Inspect verify_claim before adding a semantic reviewer. Preserve the evidence trail and add contradictory and stale-source cases to the tests. Automated search, multi-model execution and narrative synthesis are outside this preview.
