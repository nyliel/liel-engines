# Liel Media Engine

Review a draft against editorial constraints before someone decides whether to distribute it. The original [workflow](workflow.json) records five phases and four review checkpoints. It describes the wider process. The executable preview implements a subset of production checks.

Run `python liel.py media examples/media.json` from the checkout on Python 3.11+. No external libraries or accounts are used.

## Draft → checks → human review

The [input](../../examples/media.json) supplies channel, caption, hashtags, character limit, six-digit ink and paper colours, and min_contrast. The channel is a label. Set the constraints yourself. Length counts Python characters including line breaks and tags.

[Editorial checks](checks.py) flag empty captions, certain absolute promises, malformed links, repeated tags and common casing issues. Relative luminance gives a contrast ratio for solid colours. The example produces 12.6 and advances to human review. Make ink equal to paper to force revision.

The [demo](../../demo.py) takes a claim from Research and colours from Design. It produces a limited SVG text proof. Longer captions can require a different layout. These checks cannot approve claims, assess a photographic background or determine platform compliance.

Extend caption checks with positive and negative fixtures. Keep platform adapters separate and require explicit review before sending any content. This preview includes no credentials, video encoders, network posting, analytics or scheduler.
