# Liel Design Engine

Turn an established project profile into a short design brief and reusable values. Shared rules travel with project tokens so that a change to the palette can reach both a website and an editorial proof.

Run `python liel.py design examples/design.json` from the checkout on Python 3.11+. No additional packages are needed.

## Profile → context → exports

[The profile](../../examples/design.json) contains a project name, common rules, an outputs map and named token layers. Each token has a $value. Use simple CSS values. The profile revision is a short digest of the complete sorted JSON, useful for comparing runs.

[The compiler](tokens.py) appends the chosen output rules to common rules. Website and social outputs select primitives, semantic, components and motion when present. General documents and revision guides select print and illustration. Educational diagrams use illustration and print. Motion graphics select semantic, motion and primitives. Declare a profile in outputs before selecting it.

Try `python liel.py design --output general-documents`. The example returns A4 and omits web colours. The website profile produces CSS custom properties from semantic light and dark groups, motion and radius tokens. The media export carries brand colours, surfaces and typography.

Change semantic.light.brand.accent and run the demo to change the proof. The example handoff requires ink and accent in six-digit hex. Add a new layer in compile_context and test both inclusion and exclusion. The public compiler does not infer a brand from screenshots, render a site or score design fidelity. Keep project-specific choices in the profile.
