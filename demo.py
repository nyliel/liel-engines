"""Build the static examples from the four offline engines."""
from html import escape
import json
from pathlib import Path
import textwrap

from liel import ENGINES, media

ROOT = Path(__file__).parent


def sample(name):
    return json.loads((ROOT / "examples" / (name + ".json")).read_text(encoding="utf-8"))


def prepare(inputs, results):
    research = results["research"]
    if research["status"] != "verified" or research["issues"]:
        raise ValueError("Review the evidence before preparing a draft")
    colors = results["design"]["media"]["brand_colors"]
    post = media({**inputs["media"], "caption": inputs["research"]["claim"],
                  "ink": colors["ink"]["$value"], "paper": colors["accent"]["$value"]})
    if post["issues"]:
        raise ValueError(post["issues"])
    return post


def render_card(post, colors):
    lines = textwrap.wrap(post["draft"].split("\n\n")[0], width=19)
    if len(lines) > 5:
        raise ValueError("Shorten the headline to fit the card")
    title = "".join(f'<tspan x="48" y="{190+i*52}">{escape(line)}</tspan>' for i, line in enumerate(lines))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480">
<rect width="640" height="480" fill="{escape(colors['accent']['$value'])}"/>
<g font-family="monospace" fill="{escape(colors['ink']['$value'])}">
<text x="48" y="68" font-size="20">01 / {escape(post['channel'])}</text>
<text font-size="44" font-weight="bold">{title}</text>
</g></svg>"""


def build():
    inputs = {key: sample(key) for key in ENGINES}
    results = {key: fn(inputs[key]) for key, fn in ENGINES.items()}
    post = prepare(inputs, results)
    cases = {key: {"input": inputs[key], "output": results[key]} for key in ENGINES}
    return {
        "cases.js": "const cases = " + json.dumps(cases, indent=2).replace("<", r"\u003c") + ";",
        "tokens.css": results["design"]["css"],
        "proof.svg": render_card(post, results["design"]["media"]["brand_colors"]),
    }


if __name__ == "__main__":
    for name, contents in build().items():
        (ROOT / "showcase" / name).write_text(contents + "\n", newline="\n", encoding="utf-8")
