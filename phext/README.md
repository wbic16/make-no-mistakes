# phext/ — make-no-mistakes, collapsed into phext

Copyright (c) Phext, Inc.

This directory is the fork's divergence from upstream: the upstream
Node/TypeScript tool (kept intact and runnable at the repo root) rewritten
in terms of phext and 6DUML — one graph instead of three markdown tables,
a status section, and a completion log.

- `DESIGN.6duml` — the design document, written in the form it designs:
  the construct-by-construct mapping is the graph; the complete mapping
  table and the named simplifications ride in its comment appendices.
- `convert.py` — the converter and validator (stdlib-only Python):
  - `convert.py convert <plan_dag.md> <out.6duml>` reads the upstream
    format and emits the phext/6DUML form.
  - `convert.py validate <plan.6duml>` re-derives upstream's structural
    checks as graph checks: acyclicity, strict transitive reduction,
    longest-path levels vs. the as-filed Level, file-ownership
    disjointness, sibling-only sub-DAG needs, and the state-consistency
    invariants. Exit code is the verdict.
- `examples/atlas.6duml` — the worked example: upstream's
  `examples/sample_plan_dag.md` (Atlas Embedded Storage Engine) converted.
- `examples/atlas.validation.txt` — the validator's report on it.

Viewing: the `.6duml` files parse and render with wbic16/phext-lattice's
existing 6DUML tooling (`Diagram::to_svg` / `to_text`); there is no server
here to run.
