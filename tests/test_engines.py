import json
from pathlib import Path
import subprocess
import sys
import unittest

from demo import build, prepare, sample
from liel import ENGINES, design, discovery, media, research


class Engines(unittest.TestCase):
    def test_commands(self):
        for name, fn in ENGINES.items():
            output = subprocess.check_output([sys.executable, "liel.py", name])
            self.assertEqual(json.loads(output), fn(sample(name)))

    def test_reproduction(self):
        for name, contents in build().items():
            self.assertEqual((Path("showcase") / name).read_text(encoding="utf-8"), contents + "\n")

    def test_mismatch_stops_draft(self):
        inputs = {name: sample(name) for name in ENGINES}
        data = inputs["research"]
        data["claim"] = data["claim"].replace("24", "25")
        result = research(data)
        self.assertEqual(result["status"], "unverified")
        with self.assertRaises(ValueError):
            prepare(inputs, {"research": result})

    def test_evidence_limits(self):
        data = sample("research")
        self.assertEqual(research(dict(data, sources=[]))["status"], "evidence_limited")
        self.assertEqual(research(dict(data, ttl_days=1))["stale_sources"], ["catalogue"])
        data["sources"][0]["exists_verified"] = "false"
        with self.assertRaises(ValueError):
            research(data)

    def test_scope(self):
        profile = sample("design")
        self.assertIn("--brand-ink", design(profile)["css"])
        self.assertNotIn("--brand-ink", design(profile, "general-documents")["css"])
        profile["layers"]["semantic"]["light"]["brand"]["ink"]["$value"] = "red;}body{"
        with self.assertRaises(ValueError):
            design(profile)

    def test_editorial_review(self):
        for change in ({"limit": 4}, {"caption": "Guaranteed results"}, {"paper": "#14221C"},
                       {"hashtags": ["#One", "#One"]}, {"caption": "See http://example.org"}):
            self.assertEqual(media({**sample("media"), **change})["stage"], "revise")

    def test_snapshot(self):
        data = sample("discovery")
        self.assertEqual({f["rule"] for f in discovery(data)["findings"]},
                         {"canonical", "description", "accessibility"})
        data["html"] = data["html"].replace("<img", '<img alt="Seeds"')
        self.assertNotIn("accessibility", [f["rule"] for f in discovery(data)["findings"]])

    def test_invalid_inputs(self):
        for fn, change in [(discovery, {"origin": "file:///tmp"}), (research, {"claim": ""}),
                           (design, {"rules": "invalid"}), (media, {"hashtags": "#Tag"})]:
            with self.assertRaises(ValueError):
                fn({**sample(fn.__name__), **change})

    def test_handoff_uses_profile(self):
        inputs = {name: sample(name) for name in ENGINES}
        inputs["design"]["layers"]["semantic"]["light"]["brand"]["accent"]["$value"] = "#14221C"
        outputs = {name: fn(inputs[name]) for name, fn in ENGINES.items()}
        with self.assertRaisesRegex(ValueError, "contrast"):
            prepare(inputs, outputs)
