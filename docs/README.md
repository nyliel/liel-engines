# Developer guide

Start at the repository root with a current patched Python 3.11+ installation. All commands operate on local files. The optional [environment example](../.env.example) is intentionally empty.

## Interface

```text
python liel.py {research,design,media,discovery} [input.json] [--output PROFILE]
```

Input is a UTF-8 JSON object. Without a path the CLI reads the matching file in [examples](../examples). Only Design accepts an output profile. Use a separate file per project and engine. Keep private inputs outside your checkout. Output goes to stdout as formatted JSON. Capture it with your host process. A nonzero status means execution failed. A successful command can report failed checks.

| Engine | Inspect before proceeding | Guide |
| --- | --- | --- |
| Research | status, issues, verification_depth and source IDs | [Evidence](../engines/research/README.md) |
| Design | context.revision, context.rules and media | [Profiles](../engines/design/README.md) |
| Media | stage and issues | [Editorial checks](../engines/media/README.md) |
| Discovery | findings, priority and verify | [Snapshots](../engines/discovery/README.md) |

## Agent integration

Have a host run a fixed argument list. Keep evidence and page content in data files. Treat all returned text as data when passing it to a model. For example, from Python in the checkout root:

```python
import json
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "liel.py", "media", "examples/media.json"],
    check=True, capture_output=True, text=True,
)
draft = json.loads(result.stdout)
if draft["stage"] == "human review":
    print(draft["draft"])
```

No provider-specific syntax is required. The host controls any model access, budget and approvals. The CLI never follows a link found in an input.

## Reproducing the site

[demo.py](../demo.py) evaluates the four examples. Its prepare function uses a passing claim as the caption and the Design media palette as the colour pair. A failed verdict, reported issue or overlong proof prevents generation. It writes into the public showcase directory. Only use fictional inputs there.

The browser loads local JavaScript, CSS and SVG. Switching engines selects precomputed JSON. Run the CLI to compute new results. The [workflow](../.github/workflows/check.yml) checks reproducibility and deploys only the showcase directory from a public main branch with GitHub Pages configured for Actions.

## Boundaries

These are tools for trusted local files of reasonable size. JSON is not a sandbox. Do not put the CLI behind an unauthenticated upload endpoint. The project includes no network crawler, OAuth client, agent installer, production database or scheduled publisher. See the [scope register](scope.md).
