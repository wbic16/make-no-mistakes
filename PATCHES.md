# PATCHES.md — fork divergence record

Copyright (c) Phext, Inc.

This fork is upstream plus an auditable patch set. Every file that differs
from upstream is recorded here, and why. If it isn't in PATCHES.md, it
isn't a fork change.

## Baseline

- Forked from: zedlanguage/make-no-mistakes
- Fork point: commit d39f806ee966588bb82e3331541c917b2744eac7
  ("Rename remaining zed-dev-dag references and assets to make-no-mistakes")
- Fork created: 2026-11-30 (Will)
- Branch of record: exo (already the fork's default branch at fork time)
- Divergence at fork time: **zero.** At the fork point this tree is
  byte-identical to upstream at d39f806; the only pre-existing difference
  is the default branch name (exo), set by Will at fork creation.

## Leg 1 — the phext collapse: design + converter slice (2026-11-30, EE 1820)

Task 29.6.7/9.8.10/6.6.8 (Will): rewrite this project in terms of phext,
leveraging 6DUML, simplified. All changes are additive, in a new top-level
phext/ directory; no upstream file is modified, and the upstream test
suite passes (33/33) with the additions present.

- PATCHES.md (new) — this record; the baseline entry above landed first,
  at zero divergence.
- phext/DESIGN.6duml (new) — the design document in 6DUML form: book 1 =
  upstream constructs, book 2 = their phext replacements or tombstones;
  the complete mapping table and the named simplifications ride in its
  comment appendices.
- phext/README.md (new) — directory guide.
- phext/convert.py (new, executable) — plan_dag.md -> 6DUML converter and
  graph validator (stdlib-only Python). Emits canonical-order notation.
- phext/examples/atlas.6duml (new, generated) — examples/sample_plan_dag.md
  converted: 9 items, 16 sub-DAG nodes, 39 edges (23 depends + 16
  contains). Note: the sample as filed carries 16 sub-DAG rows, counted
  from its bytes.
- phext/examples/atlas.validation.txt (new) — the validator report (all
  checks pass) plus the real-parser check against phext-lattice@exo.
- phext/examples/atlas.svg (new, generated) — atlas.6duml rendered by
  phext-lattice Diagram::to_svg; evidence the existing 6DUML renderer
  consumes the collapsed form with no new viewer code.

Upstream files modified: none.
