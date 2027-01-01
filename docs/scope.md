# Release inventory

This distribution extracts offline components from four existing projects. Version 0.1.0 describes this collection alone. The original packages and their histories are separate.

| Origin | Reused | Adapted or added here | Excluded |
| --- | --- | --- | --- |
| Research 1.1 | Request routing, source and claim records, SQLite state, evidence checks, assurance helpers | Single-claim JSON entry point with fixed review date | Provider orchestration, personal memory, external tools and research archives |
| Design 1.0 | Output-specific layer selection, token flattening, CSS and media mappings | Single-file profile, revision and scoped brief | Private registries, feedback stores, reference libraries and brand assessments |
| Media 1.0 | Workflow specification, caption rules and luminance calculations | Local review result, length policy and proof renderer | Production workers, private style collections, dashboards, accounts and publishing services |
| Discovery 2.2 | HTML parser, findings and technical rules | Local snapshot adapter | Crawling, external service access, experimental investigation database and third-party audit modules |

The common CLI, examples, handoff, site and repository automation were created for this distribution. The implementation avoids shared state across engines. Each command imports only its own engine.

## Distribution boundaries

A downstream book-production system consumes design exports. It has its own editorial approvals and specialised source materials and is outside this collection. Personal preference systems, internal operations, source conversations, project records, commercial assets and customer data are excluded.

The Media workflow describes tasks beyond the executable release. The included checks are useful independently of its original publishing environment. Discovery uses the earlier standalone technical module to avoid dependencies on a newer monitoring service.

## Attribution

The Liel source packages identify nyliel as the project author. Research declares MIT in its package metadata. The collection licence covers the released original code and examples only. No external SEO skill, font, browser, model, prompt library or media asset is bundled.

Python and SQLite come from the user's installation. GitHub Actions references checkout, setup-python, upload-pages-artifact and deploy-pages by pinned revision. Those projects carry their own MIT licences and run separately. The preview image and vector illustrations were created for this repository.
