# Knowledge Bundle Update Log

## 2026-12-27

* Updated the Hugo pin to 0.173.2 for both the [Docker build](build-system/makefile.md) and the [native build](build-system/build-script.md); mirrored in [Architectural Invariants](architecture/invariants.md), [Dependency Graph](architecture/dependency-graph.md), [Staging Workflow](deployment/staging.md), and root [index.md](index.md). Validated with `./build.sh` and `make check` on Hugo 0.173.2 (SEO, pagination, Markdown, and Link-header checks all passed).

## 2026-12-17

* Updated the Hugo pin to 0.172.3 for both the [Docker build](build-system/makefile.md) and the [native build](build-system/build-script.md).
* Bumped JS dependencies to latest: `tailwindcss` 4.3.3 → 4.3.5, `@tailwindcss/cli` 4.3.2 → 4.3.5, `wrangler` 4.118.0 → 4.175.0, and the [native build](build-system/build-script.md) Node.js pin 24.18.1 → 24.24.0 (`@tailwindcss/typography` 0.5.20 and `pele` 1.13.0 were already latest). Regenerated committed CSS via [Tailwind build](build-system/tailwind-build.md); validated with `make check` on Hugo 0.172.3 and a `wrangler dev` smoke test (dotfile assets, charsets, Link headers, markdown negotiation all intact).

## 2026-12-09

* Updated the Hugo pin to 0.172.0 for both the [Docker build](build-system/makefile.md) and the [native build](build-system/build-script.md).

## 2026-12-01

* Updated the Hugo pin to 0.171.0 for both the [Docker build](build-system/makefile.md) and the [native build](build-system/build-script.md).

## 2026-11-25

* **Migration**: Replaced CDN-hosted Mermaid.js with [locally bundled Pele 1.13.0](../assets/js/diagrams.js) for HTML diagrams. Articles and Markdown output retain their original `mermaid` fences. The [browser check](../tests/check_diagrams.py) verified all 18 diagrams on 7 pages, including node and branch labels, at 320 and 1280 px.

* Updated the Hugo pin to 0.170.1 for both the [Docker build](build-system/makefile.md) and the [native build](build-system/build-script.md).

## 2026-11-14

* **Update**: Pinned Hugo version bumped from 0.168.0 to 0.170.0 across [Build Script](build-system/build-script.md), [Makefile](build-system/makefile.md), [Architectural Invariants](architecture/invariants.md), [Dependency Graph](architecture/dependency-graph.md), [Staging Workflow](deployment/staging.md), and root [index.md](index.md)
* **Migration**: Replaced the stale `hugomods/hugo` image (last versioned tag 0.165.0) with the official `ghcr.io/gohugoio/hugo:v0.170.0` image; the `Makefile` now pins the container entrypoint to the `hugo` binary (the official image entrypoint prepends `hugo` to its arguments and may run `npm i` when it finds a `package.json`), passes Hugo subcommands directly, and overrides the image `HUGO_CACHEDIR=/cache` with project-local `/src/.cache/hugo`; npm-based targets (`dependencies`, `css-build`, `css-watch`) run through a shell entrypoint — this also fixes the previously broken Docker targets noted on 2026-10-14
* **Note**: Hugo v0.170.0 removed the extended (LibSass) build, leaving a single edition; `css.Sass` with `transpiler: libsass` now errors and `hugo.IsExtended` always returns `false` — none of which affects this repository (no Sass pipeline, no shortcodes, no passthrough), and `plainify`/`truncate` template usage was re-validated via `make check`

## 2026-10-14

* **Update**: Pinned Hugo version bumped from 0.164.0 to 0.168.0 in [Build Script](build-system/build-script.md) and [Makefile](build-system/makefile.md); mirrored in [Architectural Invariants](architecture/invariants.md), [Dependency Graph](architecture/dependency-graph.md), [Staging Workflow](deployment/staging.md), and root [index.md](index.md)
* **Note**: `hugomods/hugo:0.168.0` Docker image is not published yet; local Docker targets (`make dev`/`make check`) stay broken until hugomods catches up, while `build.sh` (native pinned download) builds with 0.168.0

## 2026-08-03

* **Update**: Added [Validation](validation/) domain with SEO validation and pagination validation scripts
* **Creation**: Added [SEO Validation](validation/seo-validation.md) — validates rendered SEO metadata in Hugo output
* **Creation**: Added [Pagination Validation](validation/pagination-validation.md) — validates Hugo list pagination in rendered output
* **Creation**: Added [LLM Context](configuration/llms.txt.md) — documents the static/llms.txt file for AI agent context
* **Update**: Updated root [index.md](index.md) to include Validation domain and LLM Context reference
* **Update**: Updated [Configuration index](configuration/index.md) to include LLM Context

## 2025-01-04

* **Initialization**: Created OKF knowledge bundle for TokenBel Wiki repository at `okf/`
* **Creation**: Added [Architecture](architecture/) domain with system overview, dependency graph, and architectural invariants
* **Creation**: Added [Content Layer](content-layer/) domain documenting Markdown organization, sections, front matter, and article structure
* **Creation**: Added [Presentation Layer](presentation-layer/) domain for templates, partials, and Tailwind CSS pipeline
* **Creation**: Added [Build System](build-system/) domain covering Makefile, build.sh, and Tailwind build workflow
* **Creation**: Added [Media Publishing](media-publishing/) domain for wiki-media CLI, R2 publishing, and upload markers
* **Creation**: Added [Deployment](deployment/) domain for Cloudflare Worker configuration, wrangler config, and staging workflow
* **Creation**: Added [Configuration](configuration/) domain for hugo.yaml, package.json, and gitignore

## Notes

All concept documents follow OKF v0.1 specification:
- YAML frontmatter with type field on all concept documents
- No frontmatter on index.md files (except root)
- Numbered citations grounding all claims in repository evidence
- Stable cross-links forming navigable knowledge graph
- Chronological log entries (newest first)

Bundle scope: `tokenbel-wiki` repository root
