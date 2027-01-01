# Security

Use the latest preview with trusted local JSON files and a patched Python installation. The CLI reads local files and emits data that may include input text. It does not isolate untrusted workloads. Do not execute generated text, inject it into HTML or use preview verdicts as automatic permission to publish.

Only use public fixtures with demo.py. Its generated files are included in the site. Keep secrets, private profiles, source archives and local databases outside the repository.

For a vulnerability, use GitHub private vulnerability reporting if enabled. Otherwise contact the maintainer privately through their GitHub profile or open a public issue requesting a private contact without including any vulnerability details, credentials or personal data.
