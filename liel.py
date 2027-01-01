"""Run one offline engine on a local JSON document."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re


def research(data):
    from engines.research.core.contract import assess_research_request
    from engines.research.core.models import ClaimRecord, SourceRecord
    from engines.research.core.state import StateStore
    from engines.research.evidence.ledger import EvidenceLedger

    if not all(isinstance(data[key], str) and data[key].strip() for key in ("objective", "claim")):
        raise ValueError("Use a nonempty objective and claim")
    assessment = assess_research_request(data["objective"])
    date = datetime.strptime(data["as_of"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    if type(data["ttl_days"]) is not int or data["ttl_days"] < 0:
        raise ValueError("Use a nonnegative freshness window")
    with StateStore() as store:
        store.create_run("review", data["objective"], "local", assessment.intensity, {})
        ledger = EvidenceLedger(store, "review")
        ids = []
        for record in data["sources"]:
            source = SourceRecord(**record)
            if type(source.exists_verified) is not bool or source.source_id in ids:
                raise ValueError("Use unique source IDs and boolean existence checks")
            published = source.effective_date or source.publication_date
            if not published or datetime.strptime(published, "%Y-%m-%d").date() > date.date():
                raise ValueError("Supply a date on or before the review")
            ledger.add_source(source)
            ids.append(source.source_id)
        ledger.add_claim(ClaimRecord("claim", "review", data["claim"], ids))
        result = ledger.verify_claim("claim", reference_date=date, freshness_ttl_days=data["ttl_days"])
        return {"intensity": assessment.intensity.name, "roles": assessment.recommended_roles, **result}


def design(data, output="public-website"):
    from engines.design.tokens import compile_context, export_tokens

    if not re.fullmatch(r"[\w .-]+", data["project"]):
        raise ValueError("Use a plain project name")
    if not all(isinstance(rules, list) and all(isinstance(rule, str) for rule in rules)
               for rules in [data["rules"], data["outputs"][output]]):
        raise ValueError("Supply lists of design rules")
    bundle = compile_context(data, output)
    def check_tokens(tokens):
        for key, value in tokens.items():
            if key == "$value":
                if not re.fullmatch(r"[#\w.%, ()+-]+", str(value)) or re.search(r"url\s*\(", str(value), re.I):
                    raise ValueError("Use simple CSS token values")
            elif not key.startswith("$"):
                if not re.fullmatch(r"[\w-]+", key) or not isinstance(value, dict):
                    raise ValueError("Use named groups and $value leaves")
                check_tokens(value)
    check_tokens(bundle["layers"])
    return export_tokens(bundle)


def media(data):
    from engines.media.checks import caption, _contrast

    def rgb(value):
        if not re.fullmatch("#[0-9a-fA-F]{6}", value):
            raise ValueError("Supply #RRGGBB colours")
        return list(bytes.fromhex(value[1:]))

    if not isinstance(data["hashtags"], list) or not all(isinstance(t, str) for t in data["hashtags"]):
        raise ValueError("Use a list of hashtags")
    if not 1 <= data["min_contrast"] <= 21 or not isinstance(data["limit"], int) or data["limit"] < 1:
        raise ValueError("Check the contrast and length limits")
    text, issues = caption(data)
    ratio = _contrast({"colour": rgb(data["ink"]) + [255], "opacity": 1}, rgb(data["paper"]))
    if ratio < data["min_contrast"]:
        issues.append("Increase contrast.")
    if len(text) > data["limit"]:
        issues.append("Shorten the caption.")
    return {"channel": data["channel"], "draft": text, "contrast": round(ratio, 2),
            "issues": issues, "stage": "revise" if issues else "human review"}


def discovery(data):
    from engines.discovery.technical import analyse, run_technical_checks

    from urllib.parse import urlsplit

    origin = urlsplit(data["origin"])
    if (origin.scheme not in ("http", "https") or not origin.hostname or origin.username is not None
            or origin.path or origin.query or origin.fragment):
        raise ValueError("Specify an HTTP origin without a path or credentials")
    path = data["path"]
    if not path.startswith("/") or path.startswith("//") or path in ("/robots.txt", "/sitemap.xml"):
        raise ValueError("Specify an absolute page path")
    html = data["html"]
    page = analyse(html, data["origin"] + path, data)
    page.update(path=path, status=200, bytes=len(html.encode()))
    findings = run_technical_checks([page], {**data, "paths": [path]}, set())
    return {"title": page["title"], "findings": [item.to_dict() for item in findings]}


ENGINES = {fn.__name__: fn for fn in (research, design, media, discovery)}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=ENGINES)
    parser.add_argument("input", type=Path, nargs="?")
    parser.add_argument("--output", help="Design output profile")
    args = parser.parse_args()
    if args.output and args.engine != "design":
        parser.error("--output applies only to design")
    try:
        path = args.input or Path(__file__).parent / "examples" / (args.engine + ".json")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        result = design(data, args.output) if args.output else ENGINES[args.engine](data)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, KeyError, OSError, AttributeError, TypeError) as error:
        parser.error(str(error))
