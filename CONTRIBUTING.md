# Contributing

Use a local checkout with Python 3.11+ and SQLite. Start with a minimal fictional input that demonstrates the issue. Make changes in the relevant engine and add a regression test. Keep new integrations optional and document their data flow and licence.

```sh
python demo.py
python -m unittest discover -s tests -v
python tests/check_tree.py
git diff --check
```

Review generated assets before committing. The demo overwrites recorded examples, CSS and the proof. For site changes, open showcase/index.html at desktop and narrow widths. Use the keyboard to select every engine and check the examples against the CLI.

Only submit work you have permission to share under the repository licence. Never include real provider responses, personal information or credentials. See [security](SECURITY.md).
