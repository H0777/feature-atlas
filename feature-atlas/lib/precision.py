"""Explain static evidence, diagnose omissions and rank bounded directed paths."""

from collections import defaultdict, deque

CALLS = {"calls", "instantiates"}
WEIGHT = {"low": 1, "medium": 2, "high": 3}


def evidence(q, i):
    src, dst, relation, confidence = q.edges[i]
    matches = q.site_index.get((src, dst, relation), [])
    origin = q.raw[src].get("analyzer", "graphify")
    reasons = sorted({site["reason"] for site in matches})
    if origin == "dart" and confidence == "EXTRACTED":
        reasons.append("dart_analyzer")
    if not reasons:
        reasons = ["syntax_" + relation if confidence == "EXTRACTED" else "structural_candidate"]
    level = "low"
    if relation in CALLS:
        if set(reasons) & {"semantic_definition", "dart_analyzer", "explicit_import"}:
            level = "high"
        elif matches or confidence == "EXTRACTED":
            level = "medium"
    return dict(
        source=q.nodes[src],
        target=q.nodes[dst],
        relation=relation,
        confidence=confidence,
        strength=level,
        reasons=reasons,
        analyzer=origin,
        site_count=len(matches),
        call_lines=sorted({s["line"] for s in matches})[:8],
        runtime_verified=False,
    )


def initialize(q, graph):
    q.raw = {n["id"]: n for n in graph["nodes"]}
    q.site_index = defaultdict(list)
    q.directed = defaultdict(list)
    for n in q.raw.values():
        for site in n.get("sites", []):
            if "target" in site:
                q.site_index[n["id"], site["target"], site["relation"]].append(site)
    for i, (a, b, _, _) in enumerate(q.edges):
        q.directed[q.nodes[a]["file"]].append(i)
        if q.nodes[b]["file"] != q.nodes[a]["file"]:
            q.directed[q.nodes[b]["file"]].append(i)


def walk(q, start, depth, symbols, direction):
    distances = {start: 0}
    parent = {}
    quality = {start: 4}
    predecessors = defaultdict(set)
    todo = deque([start])
    while todo:
        key = todo.popleft()
        d = distances[key] + 1
        if d > depth:
            continue
        for i in (q.incident if symbols else q.directed).get(key, ()):
            a, b, rel, _ = q.edges[i]
            if direction == "callers" and rel not in CALLS:
                continue
            if symbols:
                if "file" in (q.nodes[a]["kind"], q.nodes[b]["kind"]):
                    continue
            else:
                a, b = q.nodes[a]["file"], q.nodes[b]["file"]
            if a == b or (direction == "callers" and b != key) or (direction == "dependencies" and a != key):
                continue
            nxt = b if a == key else a
            if distances.get(nxt, d) < d:
                continue
            if nxt not in distances:
                distances[nxt] = d
                todo.append(nxt)
            predecessors[nxt].add(key)
            strength = min(quality[key], WEIGHT[evidence(q, i)["strength"]])
            if strength > quality.get(nxt, 0):
                parent[nxt] = key, i
                quality[nxt] = strength
    return distances, parent, quality, predecessors


def disjoint(key, parents, predecessors):
    """Lower bound. Keep the displayed path first, then exclude its interior vertices."""
    if key not in parents:
        return 0
    start = key
    used = set()
    while start in parents:
        start = parents[start][0]
        used.add(start)
    used.discard(start)
    count = 1
    budget = 8192
    while count < 8 and used and budget > 0:
        todo = deque([key])
        nxt = {}
        while todo and start not in nxt and budget > 0:
            end = todo.popleft()
            options = predecessors.get(end, ())
            budget -= len(options)
            if budget < 0:
                return count
            for src in sorted(options):
                if src not in used and src not in nxt:
                    nxt[src] = end
                    todo.append(src)
        if start not in nxt:
            break
        node = nxt[start]
        while node != key:
            used.add(node)
            node = nxt[node]
        count += 1
    return count


def explain_path(q, path, key, parents, predecessors):
    steps = []
    independent = disjoint(key, parents, predecessors)
    last = len(predecessors.get(key, ()))
    while key in parents:
        key, i = parents[key]
        steps.append(evidence(q, i))
    level = min((s["strength"] for s in steps), key=WEIGHT.get, default="high")
    if len(steps) > 1 and level == "high":
        level = "medium"
    path.update(
        strength=level,
        reason="direct_binding" if not steps else "structural_path",
        steps=steps[::-1],
        distinct_last_hops=last,
        disjoint_shortest_paths_min=independent,
        runtime_verified=False,
    )
    return path


def diagnostics(q, cmd, limit, offset, feature=None):
    by_name = defaultdict(list)
    for row in q.raw.values():
        if row.get("kind") not in ("file", "type"):
            by_name[row["label"].lstrip(".").removesuffix("()"), row.get("analyzer")].append(row)

    def rows():
        if cmd == "unresolved":
            for n in q.raw.values():
                for site in n.get("sites", ()):
                    if "target" in site:
                        continue
                    opts = by_name[site["name"], n.get("analyzer")]
                    yield dict(
                        file=n["file"],
                        line=site["line"],
                        caller=n["label"],
                        name=site["name"],
                        reason="ambiguous_name" if len(opts) > 1 else "unresolved_receiver_or_external",
                        action="inspect receiver type and selected imports",
                        candidate_count=len(opts),
                        candidates=[dict(q.nodes[t["id"]], owner=t.get("owner", "")) for t in opts[:8]],
                    )
        else:
            if feature and feature not in q.records:
                raise ValueError("unknown feature")
            indexed = defaultdict(list)
            for n in q.nodes.values():
                indexed[n["label"], n.get("kind")].append(n)
            for fid in sorted(q.sources):
                if feature and fid != feature:
                    continue
                for row in q.binding_diagnostics(fid):
                    if row["status"] == "recorded_symbol":
                        continue
                    if "label" in row:
                        opts = indexed[row["label"], row["kind"]]
                        local = [n for n in opts if n["file"] == row["file"]]
                        opts = local or opts
                    else:
                        opts = [
                            q.nodes[k]
                            for k in q.files.get(row["file"], ())
                            if q.nodes[k].get("kind") != "file"
                        ]
                    candidates = [
                        dict(feature=fid, **{k: n[k] for k in ("file", "label", "kind", "line")})
                        for n in opts[:8]
                        if n.get("line") and n.get("kind") in ("method", "callable", "type", "symbol")
                    ]
                    yield dict(
                        feature=fid,
                        original=row,
                        reason=row["status"],
                        candidates=candidates,
                        candidate_count=len(opts),
                    )

    page = []
    total = 0
    for item in rows():
        if offset <= total < offset + limit:
            page.append(item)
        total += 1
    return dict(
        kind=cmd,
        items=page,
        count=total,
        next_offset=offset + limit if offset + limit < total else None,
        advisory_only=True,
        written=False,
        acceptance_proven=False,
    )
