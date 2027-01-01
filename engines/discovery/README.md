# Liel Discovery Engine

Inspect what a search engine could read from a saved page. A finding records the observation, expectation, proposed fix and a way to verify it. This makes the output useful in a review without granting access to a live site.

From the root, run `python liel.py discovery examples/discovery.json` with Python 3.11+. Only the standard library is required.

## Snapshot → signals → findings

Copy the [sample](../../examples/discovery.json). Use an origin without a trailing slash, an absolute path starting with / and an html string. Set requireSharing to true to check social metadata or htmlBudget to a byte ceiling.

[The parser](technical.py) extracts titles, headings, links, metadata and structured data. Checks compare the signals against the expected canonical address and page requirements. [Finding](models.py) carries the rule, priority and evidence. The example reports a missing canonical, description and image alternative. Add meaningful alt text to the image and rerun to remove the accessibility finding.

The CLI assumes a successful HTTP response. It neither fetches the origin nor executes scripts. Results cannot establish indexing, ranking or accessibility conformance. Network monitoring, dashboards and authenticated search-provider data are excluded.

To extend it, add a rule to run_technical_checks, return a Finding and test against both passing and failing snapshots. Review any evidence before incorporating it into a research record. There is no automatic bridge in this release.
