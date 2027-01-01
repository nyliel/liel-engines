![Liel Engines — Research, Design, Media and Discovery](showcase/preview.png)

# Liel Engines

Four offline Python tools for checking the evidence behind a claim, applying a project’s design rules, reviewing a social post and inspecting HTML. Each takes a JSON file and returns a result you can inspect, save or pass to another tool.

**0.1.0 · Developer preview** · [Interactive examples](https://nyliel.github.io/liel-engines/) · [Technical guide](docs/README.md) · [Release scope](docs/scope.md)

When an assistant drafts a page, its reasoning can disappear with the conversation. Liel keeps the important inputs outside the model. A source passage, a palette or a caption limit can be reviewed in a diff and run through the same checks tomorrow.

| Engine | Try it on | Inspect |
| --- | --- | --- |
| [Research](engines/research/README.md) | A claim about a seed inventory | Source independence, numeric discrepancies, freshness and verification depth |
| [Design](engines/design/README.md) | A website or print profile | Applicable rules, revision, CSS variables and media colours |
| [Media](engines/media/README.md) | A bulletin caption and palette | Hashtag, promise, link, length and contrast findings |
| [Discovery](engines/discovery/README.md) | An HTML snapshot | Canonical, description, heading, language and image findings with suggested fixes |

## Run the examples

Use Python 3.11+ with SQLite support. The checkout is the installation. No package downloads, environment variables, cloud services or model keys are required.

```sh
git clone https://github.com/nyliel/liel-engines.git
cd liel-engines
python liel.py research
python liel.py design examples/design.json --output general-documents
python liel.py media
python liel.py discovery
python -m unittest discover -s tests -v
```

Use `python3` or `py -3.11` if needed. Copy an [example](examples) and pass the new path after the engine name.

## What the checks catch

The fictional catalogue lists **24 seed varieties**. Change the claim alone to **25**. Research returns `unverified` and identifies the missing number. Its original `verified` status means the supplied passage passed lexical checks. A human still needs to authenticate the source and review its meaning.

```mermaid
flowchart LR
    S[Claim and sources] --> R[Research] --> G{Demo check}
    G -->|Mismatch| H[Review evidence]
    G -->|Pass| M[Media]
    P[Project profile] --> D[Design] -->|Palette| M
    D --> CSS[Website CSS]
    M -->|Checks pass| A[SVG proof for review]
    HTML[HTML snapshot] --> X[Discovery] --> F[Findings]
```

Run `python demo.py` to regenerate the [proof](showcase/proof.svg), [CSS](showcase/tokens.css) and recorded example data. Open `showcase/index.html` locally. This small example connects three engines and runs Discovery independently. It never posts content.

## Development

The stable surface for this preview is the command line. Python internals and JSON fields may change before 1.0. Any local agent able to run a process and read JSON can use the same commands. No model or hosted integration has been certified.

See [contributing](CONTRIBUTING.md), [security](SECURITY.md), [changes](CHANGELOG.md) and [licensing](LICENSE).
