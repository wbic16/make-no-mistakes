#!/usr/bin/env python3
"""plan_dag.md -> phext/6DUML converter and structural validator.

Copyright (c) Phext, Inc.

Leg 1 of the make-no-mistakes collapse (see phext/DESIGN.6duml): upstream's
three markdown tables + status prose + completion log become ONE 6DUML
graph (wbic16/phext-lattice src/uml6d_diagram.rs notation):

  rings        -> the Book dimension of the address (R0 = book 1, ...)
  items        -> nodes at 5D addresses  1.<book>.<item>/1.1
  sub-DAG rows -> the same graph one dimension down (Section):
                  1.<book>.<item>/<sub+1>.1, joined by `contains` edges
  Needs        -> typed `depends` edges (dependent -> prerequisite)
  state        -> leading [state] / [state:owner] token in the node label
  Level/Size/Hard/Files -> `# meta` comment lines (the diagram notation has
                  no attribute slot; in the full phext these are the item
                  scroll's own fields -- leg 2)
  completion   -> `# log` comment lines: the node's trace. In the full
                  phext the log IS the Collection walk over the item's
                  address (Design -> Source -> Tests); the projection
                  flattens it to comments.
  ## Status    -> DROPPED. It is a derived view of node states, never stored.

Usage:
  convert.py convert  <plan_dag.md> <out.6duml>
  convert.py validate <plan.6duml> [--source <plan_dag.md>]

validate re-derives upstream's structural checks as graph checks:
acyclicity, strict transitive reduction, longest-path levels (compared
against the as-filed Level in the meta lines), file-ownership disjointness,
reference validity, and the SKILL.md state-consistency invariants.
Exit status is nonzero when any hard check fails.
"""

import re
import sys
from collections import defaultdict, deque

STATES = ("done", "verified", "verifying", "active", "blocked",
          "waiting", "deferred", "scheduled")

PREFIX_RE = re.compile(
    r"^(Done|Verified|Verifying|Active|Blocked|Waiting|Deferred)"
    r"(?:\s*\[([^\]]+)\])?:\s*(.*)$")
LABEL_STATE_RE = re.compile(r"^\[([a-z]+)(?::([^\]]+))?\]\s*(.*)$")


# --------------------------------------------------------------------------
# upstream plan_dag.md parsing
# --------------------------------------------------------------------------

def split_row(line):
    """Split a markdown table row on unescaped pipes; unescape \\|."""
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    cells, cur, i = [], "", 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            cur += "|"
            i += 2
        elif line[i] == "|":
            cells.append(cur.strip())
            cur = ""
            i += 1
        else:
            cur += line[i]
            i += 1
    cells.append(cur.strip())
    return cells


def is_separator(cells):
    return all(re.fullmatch(r":?-{3,}:?", c or "---") for c in cells)


def parse_files(cell):
    spans = re.findall(r"`([^`]+)`", cell)
    if spans:
        return spans
    return [c.strip() for c in cell.split(",") if c.strip()]


def parse_needs(cell):
    cell = cell.strip()
    if not cell or cell.lower() == "none":
        return []
    return [c.strip() for c in cell.split(",") if c.strip()]


def parse_state_title(title):
    m = PREFIX_RE.match(title.strip())
    if not m:
        return "scheduled", None, title.strip()
    return m.group(1).lower(), m.group(2), m.group(3).strip()


def parse_plan(text):
    plan = {"title": "", "wave": "", "rings": [], "items": [],
            "subs": [], "log": []}
    section = None
    log_entry = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("# ") and not plan["title"]:
            plan["title"] = line[2:].strip()
            continue
        if line.startswith("Current wave:"):
            plan["wave"] = line.split(":", 1)[1].strip()
            continue
        if line.startswith("## "):
            section = line[3:].strip().lower()
            log_entry = None
            continue
        if section == "completion log" and line.startswith("### "):
            head = line[4:].strip()
            parts = re.split(r"\s+—\s+", head, maxsplit=1)
            log_entry = {"id": parts[0].strip(),
                         "ts": parts[1].strip() if len(parts) > 1 else "",
                         "prose": ""}
            plan["log"].append(log_entry)
            continue
        if log_entry is not None and section == "completion log":
            log_entry["prose"] += " " + line.strip()
            continue
        if not line.startswith("|"):
            continue
        cells = split_row(line)
        if is_separator(cells):
            continue
        if section == "rings" and len(cells) >= 2 and cells[0] != "Ring":
            plan["rings"].append({"ring": cells[0], "title": cells[1]})
        elif section == "items by level" and len(cells) >= 7 \
                and cells[1] != "Id":
            state, owner, title = parse_state_title(cells[2])
            plan["items"].append({
                "level": int(cells[0]), "id": cells[1], "title": title,
                "state": state, "owner": owner, "size": cells[3],
                "hard": cells[4], "needs": parse_needs(cells[5]),
                "files": parse_files(cells[6])})
        elif section == "module sub-dags" and len(cells) >= 5 \
                and cells[1] != "Id":
            state, owner, title = parse_state_title(cells[2])
            plan["subs"].append({
                "parent": cells[0], "id": cells[1], "title": title,
                "state": state, "owner": owner,
                "needs": parse_needs(cells[3]),
                "files": parse_files(cells[4])})
    for e in plan["log"]:
        e["prose"] = re.sub(r"\s+", " ", e["prose"]).strip()
    return plan


# --------------------------------------------------------------------------
# addressing: rings are Books, items are Chapters, sub-DAGs one dim down
# --------------------------------------------------------------------------

def ring_index(item_id):
    m = re.match(r"^[A-Za-z]+(\d+)-", item_id)
    if not m:
        raise ValueError(f"item id {item_id!r} carries no ring prefix")
    return int(m.group(1))


def item_number(item_id):
    m = re.match(r"^[A-Za-z]+\d+-(\d+)", item_id)
    if not m:
        raise ValueError(f"item id {item_id!r} carries no item number")
    return int(m.group(1))


def word_of(item_id):
    return item_id.lower()


def sub_word_of(sub):
    return f"{word_of(sub['parent'])}-{sub['id'].lower()}"


def addresses(plan):
    """word -> 5D address for every item and sub-DAG node."""
    addr = {}
    subs_by_parent = defaultdict(list)
    for s in plan["subs"]:
        subs_by_parent[s["parent"]].append(s)
    for it in plan["items"]:
        book = ring_index(it["id"]) + 1
        chap = item_number(it["id"])
        addr[word_of(it["id"])] = f"1.{book}.{chap}/1.1"
        for k, s in enumerate(subs_by_parent[it["id"]]):
            addr[sub_word_of(s)] = f"1.{book}.{chap}/{k + 2}.1"
    return addr


def label_of(state, owner, title):
    if state == "scheduled":
        return title
    tok = f"[{state}:{owner}]" if owner else f"[{state}]"
    return f"{tok} {title}"


def emit(plan):
    addr = addresses(plan)
    out = []
    out.append("# make-no-mistakes plan, in phext/6DUML form.")
    out.append("# Copyright (c) Phext, Inc.")
    out.append("# Generated by phext/convert.py from the upstream plan_dag.md"
               " format; see phext/DESIGN.6duml for the mapping.")
    out.append("# One graph: rings are Books, items are nodes, Needs are"
               " depends edges, sub-DAGs are the same graph one dimension"
               " down (Section).")
    for r in plan["rings"]:
        out.append(f"# ring {r['ring']} = book {ring_index(r['ring'] + '-0') + 1}"
                   f" — {r['title']}")
    if plan["wave"]:
        out.append(f"# wave: {plan['wave']}")
    out.append("# note: the upstream ## Status prose section is DROPPED —"
               " it is a derived view of node states, never stored.")
    out.append("")
    out.append(f'diagram "{plan["title"]}"')
    out.append("phase Design")
    out.append("")
    subs_by_parent = defaultdict(list)
    for s in plan["subs"]:
        subs_by_parent[s["parent"]].append(s)

    def akey(a):
        m = ADDR_RE.match(a)
        return tuple(int(x) for x in m.groups())

    # Emit in the notation's canonical order (uml6d_diagram.rs to_notation:
    # words by word, nodes by address, edges by from/to/relation), so the
    # emitted file parses to a Diagram that is a fixed point of to_notation.
    for w in sorted(addr):
        out.append(f"word {w} {addr[w]}")
    out.append("")
    node_lines = {}
    for it in plan["items"]:
        w = word_of(it["id"])
        node_lines[w] = [
            f'node {w} "{label_of(it["state"], it["owner"], it["title"])}"',
            f"# meta {w} | level={it['level']} | size={it['size']}"
            f" | hard={it['hard']} | files={', '.join(it['files'])}"]
        for s in subs_by_parent[it["id"]]:
            sw = sub_word_of(s)
            node_lines[sw] = [
                f'node {sw} '
                f'"{label_of(s["state"], s["owner"], s["title"])}"',
                f"# meta {sw} | files={', '.join(s['files'])}"]
    for w in sorted(node_lines, key=lambda x: akey(addr[x])):
        out.extend(node_lines[w])
    out.append("")
    edges = []
    for it in plan["items"]:
        for need in it["needs"]:
            edges.append((word_of(it["id"]), word_of(need), "depends"))
        for s in subs_by_parent[it["id"]]:
            edges.append((word_of(it["id"]), sub_word_of(s), "contains"))
            for need in s["needs"]:
                sib = f"{word_of(it['id'])}-{need.lower()}"
                edges.append((sub_word_of(s), sib, "depends"))
    edges.sort(key=lambda e: (akey(addr[e[0]]), akey(addr[e[1]]), e[2]))
    for f, t, rel in edges:
        out.append(f"edge {f} -> {t} : {rel}")
    out.append("")
    out.append("# === completion log — the node's trace. In the full phext")
    out.append("# === these are the item's scrolls read across phases")
    out.append("# === (the Collection walk IS the log); the projection")
    out.append("# === flattens them to comment lines, prose verbatim.")
    for e in plan["log"]:
        out.append(f"# log {word_of(e['id'])} | {e['ts']} | {e['prose']}")
    out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------
# 6DUML parsing (faithful mirror of uml6d_diagram.rs statement grammar)
# --------------------------------------------------------------------------

ADDR_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)/(\d+)\.(\d+)$")
WORD_RE = re.compile(r"^word\s+(\S+)\s+(\S+)$")
NODE_RE = re.compile(r'^node\s+(\S+)\s+"([^"]*)"(?:\s+@\s+(\S+))?$')
EDGE_RE = re.compile(r'^edge\s+(\S+)\s+->\s+(\S+)\s+:\s+(\S+)'
                     r'(?:\s+"([^"]*)")?$')


def parse_6duml(text):
    g = {"name": "", "phase": "", "words": {}, "nodes": {},
         "edges": [], "meta": {}, "log": []}
    errors = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            body = line[1:].strip()
            if body.startswith("meta "):
                parts = [p.strip() for p in body[5:].split("|")]
                meta = {}
                for p in parts[1:]:
                    if "=" in p:
                        k, v = p.split("=", 1)
                        meta[k.strip()] = v.strip()
                g["meta"][parts[0]] = meta
            elif body.startswith("log "):
                parts = [p.strip() for p in body[4:].split("|", 2)]
                g["log"].append({"word": parts[0],
                                 "ts": parts[1] if len(parts) > 1 else "",
                                 "prose": parts[2] if len(parts) > 2 else ""})
            continue
        if line.startswith("diagram "):
            m = re.match(r'^diagram\s+"([^"]*)"$', line)
            if not m:
                errors.append(f"line {n}: malformed diagram statement")
            else:
                g["name"] = m.group(1)
            continue
        if line.startswith("phase "):
            g["phase"] = line.split(None, 1)[1]
            continue
        m = WORD_RE.match(line)
        if m:
            w, a = m.group(1), m.group(2)
            if not ADDR_RE.match(a):
                errors.append(f"line {n}: bad address {a!r}")
            elif w in g["words"] and g["words"][w] != a:
                errors.append(f"line {n}: word {w!r} bound to two addresses")
            g["words"][w] = a
            continue
        m = NODE_RE.match(line)
        if m:
            ref, label = m.group(1), m.group(2)
            addr = g["words"].get(ref, ref)
            if not ADDR_RE.match(addr):
                errors.append(f"line {n}: unresolvable node ref {ref!r}")
            elif addr in g["nodes"]:
                errors.append(f"line {n}: duplicate node at {addr}")
            sm = LABEL_STATE_RE.match(label)
            state, owner = ("scheduled", None)
            if sm:
                state, owner = sm.group(1), sm.group(2)
            g["nodes"][addr] = {"ref": ref, "label": label,
                                "state": state, "owner": owner}
            continue
        m = EDGE_RE.match(line)
        if m:
            f = g["words"].get(m.group(1), m.group(1))
            t = g["words"].get(m.group(2), m.group(2))
            if not ADDR_RE.match(f) or not ADDR_RE.match(t):
                errors.append(f"line {n}: unresolvable edge ref")
            g["edges"].append({"from": f, "to": t, "rel": m.group(3)})
            continue
        errors.append(f"line {n}: unrecognized statement: {line[:60]!r}")
    return g, errors


# --------------------------------------------------------------------------
# graph checks
# --------------------------------------------------------------------------

def levels_of(nodes, edges):
    """Longest-path levels over depends edges; None if cyclic."""
    adj = defaultdict(list)
    indeg = {v: 0 for v in nodes}
    for e in edges:
        adj[e["to"]].append(e["from"])   # prereq -> dependent
        indeg[e["from"]] += 1
    lvl = {v: 0 for v in nodes}
    q = deque([v for v in nodes if indeg[v] == 0])
    seen = 0
    while q:
        v = q.popleft()
        seen += 1
        for dep in adj[v]:
            lvl[dep] = max(lvl[dep], lvl[v] + 1)
            indeg[dep] -= 1
            if indeg[dep] == 0:
                q.append(dep)
    return lvl if seen == len(nodes) else None


def redundant_edges(edges):
    """Edges (u,v) where v is reachable from u without that edge."""
    adj = defaultdict(set)
    for e in edges:
        adj[e["from"]].add(e["to"])
    bad = []
    for e in edges:
        u, v = e["from"], e["to"]
        # reachability from u with the direct edge u->v removed
        stack = [x for x in adj[u] if x != v]
        seen = set(stack)
        found = False
        while stack and not found:
            x = stack.pop()
            if x == v:
                found = True
                break
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        if found:
            bad.append(e)
    return bad


def paths_overlap(a, b):
    a, b = a.rstrip("/"), b.rstrip("/")
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def ownership_violations(meta_by_word, words_by_addr):
    """Pairwise prefix-overlap check within one ownership scope."""
    entries = []
    for w, meta in meta_by_word.items():
        for f in [x.strip() for x in meta.get("files", "").split(",")
                  if x.strip()]:
            entries.append((w, f))
    bad = []
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            if paths_overlap(entries[i][1], entries[j][1]):
                bad.append((entries[i], entries[j]))
    return entries, bad


def addr_key(a):
    m = ADDR_RE.match(a)
    return tuple(int(x) for x in m.groups())


def validate(text):
    g, errors = parse_6duml(text)
    report = []
    fails = []

    def check(ok, msg):
        report.append(("PASS" if ok else "FAIL") + "  " + msg)
        if not ok:
            fails.append(msg)

    check(not errors, f"notation well-formed ({len(errors)} parse errors)")
    for e in errors:
        report.append("      " + e)

    nodes = g["nodes"]
    item_addrs = {a for a in nodes if a.endswith("/1.1")}
    sub_addrs = set(nodes) - item_addrs
    dep = [e for e in g["edges"] if e["rel"] == "depends"]
    item_dep = [e for e in dep if e["from"] in item_addrs]
    sub_dep = [e for e in dep if e["from"] in sub_addrs]
    contains = [e for e in g["edges"] if e["rel"] == "contains"]
    report.append(f"INFO  graph: {len(item_addrs)} items, "
                  f"{len(sub_addrs)} sub-DAG nodes, {len(dep)} depends edges "
                  f"({len(item_dep)} item + {len(sub_dep)} sub), "
                  f"{len(contains)} contains edges")

    # reference validity is folded into parse (unresolvable refs are errors)
    # acyclicity + levels
    ilvl = levels_of(item_addrs, item_dep)
    check(ilvl is not None, "item depends graph is acyclic")
    slvl = levels_of(sub_addrs, sub_dep)
    check(slvl is not None, "sub-DAG depends graph is acyclic")

    # sibling-only sub needs: a sub's depends target shares its chapter
    def chapter(a):
        return addr_key(a)[:3]
    sib_bad = [e for e in sub_dep if chapter(e["from"]) != chapter(e["to"])]
    check(not sib_bad,
          f"sub-DAG needs are sibling-only ({len(sib_bad)} violations)")

    # transitive reduction
    red_i = redundant_edges(item_dep)
    red_s = redundant_edges(sub_dep)
    check(not red_i and not red_s,
          f"transitive reduction: {len(dep)} depends edges stated, "
          f"{len(red_i) + len(red_s)} redundant, "
          f"{len(dep) - len(red_i) - len(red_s)} after reduction")

    # levels: recomputed vs as-filed (meta level=)
    if ilvl is not None:
        mism = []
        for a in sorted(item_addrs, key=addr_key):
            w = nodes[a]["ref"]
            filed = g["meta"].get(w, {}).get("level")
            if filed is None or int(filed) != ilvl[a]:
                mism.append((w, filed, ilvl[a]))
        check(not mism,
              f"longest-path levels: {len(item_addrs) - len(mism)}/"
              f"{len(item_addrs)} recomputed levels match the as-filed Level")
        for w, f, r in mism:
            report.append(f"      {w}: filed={f} recomputed={r}")

    # file ownership disjointness, per scope
    words_by_addr = {a: nodes[a]["ref"] for a in nodes}
    item_meta = {nodes[a]["ref"]: g["meta"].get(nodes[a]["ref"], {})
                 for a in item_addrs}
    ent, bad = ownership_violations(item_meta, words_by_addr)
    check(not bad,
          f"item file ownership disjoint: {len(ent)} paths, "
          f"{len(ent) * (len(ent) - 1) // 2} pairs checked, "
          f"{len(bad)} overlaps")
    sub_meta_all = {nodes[a]["ref"]: g["meta"].get(nodes[a]["ref"], {})
                    for a in sub_addrs}
    ent2, bad2 = ownership_violations(sub_meta_all, words_by_addr)
    check(not bad2,
          f"sub-DAG file ownership disjoint: {len(ent2)} paths, "
          f"{len(bad2)} overlaps")

    # state-consistency invariants (SKILL.md 2.3)
    state = {a: nodes[a]["state"] for a in nodes}
    prereqs = defaultdict(set)
    for e in dep:
        prereqs[e["from"]].add(e["to"])
    subs_of = defaultdict(set)
    for e in contains:
        subs_of[e["from"]].add(e["to"])
    viol = []
    for a in nodes:
        st = state[a]
        if st == "done" and any(state[p] != "done" for p in prereqs[a]):
            viol.append(f"{nodes[a]['ref']}: done with non-done prerequisite")
        if st == "verified" and any(state[p] not in ("done", "verified")
                                    for p in prereqs[a]):
            viol.append(f"{nodes[a]['ref']}: verified with unsealed prerequisite")
        if a in item_addrs and st == "done" and \
                any(state[s] != "done" for s in subs_of[a]):
            viol.append(f"{nodes[a]['ref']}: done with non-done sub-node")
        if a in item_addrs and st == "verified" and \
                any(state[s] not in ("done", "verified") for s in subs_of[a]):
            viol.append(f"{nodes[a]['ref']}: verified with unsealed sub-node")
    logged = {e["word"] for e in g["log"]}
    for a in item_addrs:
        if state[a] == "done" and nodes[a]["ref"] not in logged:
            viol.append(f"{nodes[a]['ref']}: done with no completion log entry")
    check(not viol, f"state consistency: {len(viol)} violations")
    for v in viol:
        report.append("      " + v)

    # derived state: scheduled nodes whose prerequisites are all done
    ready = [nodes[a]["ref"] for a in nodes
             if state[a] == "scheduled"
             and prereqs[a] and all(state[p] == "done" for p in prereqs[a])]
    report.append(f"INFO  derived Ready set (scheduled, all needs done): "
                  f"{ready if ready else 'empty'}")
    refined = sum(1 for a in item_addrs if subs_of[a])
    report.append(f"INFO  sub-DAG coverage: {refined}/{len(item_addrs)} "
                  f"items refined")
    report.append(f"INFO  completion log entries: {len(g['log'])}")
    return report, fails


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "convert":
        with open(argv[2]) as f:
            plan = parse_plan(f.read())
        out = emit(plan)
        with open(argv[3], "w") as f:
            f.write(out)
        addr = addresses(plan)
        print(f"converted {argv[2]} -> {argv[3]}: "
              f"{len(plan['items'])} items, {len(plan['subs'])} sub-DAG rows, "
              f"{len(addr)} nodes addressed")
        return 0
    if cmd == "validate":
        with open(argv[2]) as f:
            report, fails = validate(f.read())
        for line in report:
            print(line)
        print("VALIDATION:", "FAILED" if fails else "ALL CHECKS PASS")
        return 1 if fails else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
