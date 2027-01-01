"""Fast release hygiene and local documentation checks for a Git checkout."""
from pathlib import Path
import re
import subprocess

files = subprocess.check_output(["git", "ls-files", "-z"]).decode().strip("\0").split("\0")
for name in files:
    path = Path(name)
    assert not path.is_symlink(), name
    if name == "showcase/preview.png":
        continue
    assert path.suffix in {".md", ".py", ".json", ".js", ".html", ".svg", ".css", ".yml"} or name in {
        "LICENSE", ".env.example", ".gitignore", ".gitattributes"
    }, name
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"(?i)(?:[a-z]:[\\/]users[\\/]|/hom[e]/[^/]+/|gh[pousr]_[\w]{30,}|AKIA[A-Z0-9]{16}|-----BEGIN PRIVAT[E] KEY-----)", text), name
    if path.suffix in {".md", ".html"}:
        for link in re.findall(r'\]\(([^)]+)\)|(?:src|href)="([^"]+)"', text):
            target = (link[0] or link[1]).split("#")[0]
            if target and not target.startswith("https://"):
                assert (path.parent / target).exists(), (name, target)
print(f"Checked {len(files)} paths")
