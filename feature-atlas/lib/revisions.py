"""Compare scoped blob snapshots. Never check out, invoke filters or run a build."""

from collections import defaultdict
import hashlib
import os
from pathlib import Path
import tempfile

import atlas_cache as cache
import bridge
import git_changes as git
import graph_backend


def manifest(root, rev, scopes):
    paths = [] if "." in scopes else scopes
    staged = rev == ":index"
    command = ["ls-files", "--stage", "-z"] if staged else ["ls-tree", "-rz", "--full-tree", rev]
    entries = git._git(root, *command, "--", *paths).split(b"\0")
    if entries.pop():
        raise ValueError("incomplete Git snapshot")
    result = {}
    for entry in entries:
        header, raw = entry.split(b"\t", 1)
        name = git._eligible(raw, scopes, graph_backend.SUPPORTED)
        if not name:
            continue
        if not all(cache._safe_name(part) for part in Path(name).parts):
            raise ValueError("narrow comparison to a permitted source directory")
        mode, second, third = header.split()
        oid = second if staged else third
        if (
            mode not in (b"100644", b"100755")
            or (staged and third != b"0")
            or name in result
            or not git._HASH.fullmatch(oid.decode())
        ):
            raise ValueError("expected regular, resolved Git blobs only")
        result[name] = oid
    if len(result) > cache.MAX_FILES:
        raise ValueError("Git snapshot exceeds file limit")
    return result


def blobs(root, index):
    if not index:
        return {}
    with tempfile.TemporaryFile() as stream:
        stream.write(b"".join(v + b"\n" for v in index.values()))
        stream.seek(0)
        raw = git._git(
            root, "cat-file", "--batch", stream=stream, cap=cache.MAX_TOTAL_BYTES + 128 * len(index)
        )
    result = {}
    offset = total = 0
    for path, oid in index.items():
        end = raw.index(b"\n", offset)
        sha, kind, count = raw[offset:end].split()
        size = int(count)
        total += size
        offset = end + 1
        data = raw[offset : offset + size]
        offset += size + 1
        if (
            sha != oid
            or kind != b"blob"
            or not 0 <= size <= cache.MAX_FILE_BYTES
            or total > cache.MAX_TOTAL_BYTES
            or len(data) != size
            or raw[offset - 1 : offset] != b"\n"
            or not cache._text(data)
        ):
            raise ValueError("invalid, non-text or oversized Git source")
        result[path] = data
    if offset != len(raw):
        raise ValueError("unexpected Git blob payload")
    return result


def build(root, fd, base, inputs, extract, stamp):
    if not inputs:
        return dict(nodes=[], edges=[], checkout_id=stamp)
    if root == base or base in root.parents or root in base.parents:
        raise ValueError("choose a checkout outside the cache")
    key = hashlib.sha256(("compare:" + stamp).encode()).hexdigest()
    with cache._cache_directory(base, key, fd) as (folder, parent), cache._locked(parent) as lock:
        cache._recover(parent)
        with cache._snapshot(folder, parent, inputs, lock) as stage:
            graph = cache._graph(extract(stage, sorted(inputs)), stage)
    return dict(graph, checkout_id=stamp)


def symbols(q):
    groups = defaultdict(list)
    for n in q.raw.values():
        if n["kind"] != "file":
            groups[n["file"], n.get("owner", ""), n["kind"], n["label"]].append(n)
    return groups


def edits(left, right, limit, offset):
    a, b = symbols(left), symbols(right)
    rows = []

    def add(change, src=None, dst=None):
        def public(node):
            return {k: node.get(k) for k in ("file", "label", "owner", "line", "kind")} if node else None

        rows.append(
            dict(
                change=change,
                before=public(src),
                after=public(dst),
                compatibility_review=change not in ("body_changed", "added"),
            )
        )

    removed, added = defaultdict(list), defaultdict(list)
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k, []), b.get(k, [])
        if len(x) > 1 or len(y) > 1:
            if x != y:
                add("overload_review", next(iter(x), None), next(iter(y), None))
        elif x and y:
            for field, kind in [("signature_hash", "signature_changed"), ("body_hash", "body_changed")]:
                if x[0].get(field) != y[0].get(field):
                    add(kind, x[0], y[0])
                    break
        else:
            n = (x or y)[0]
            (removed if x else added)[n["kind"], n.get("body_hash")].append(n)
    for key in sorted(set(removed) | set(added), key=str):
        x, y = removed[key], added[key]
        if key[1] and len(x) == len(y) == 1:
            add("possible_move_or_rename", x[0], y[0])
        else:
            for n in x:
                add("removed", n)
            for n in y:
                add("added", None, n)

    def calls(q):
        def name(uid):
            n = q.raw[uid]
            return (n["file"], n.get("owner", ""), n["label"])

        return {(name(a), r, name(b)) for a, b, r, _ in q.edges if r in ("calls", "instantiates")}

    old, new = calls(left), calls(right)
    return dict(
        declarations=rows[offset : offset + limit],
        declaration_change_count=len(rows),
        removed_calls=sorted(old - new)[offset : offset + limit],
        added_calls=sorted(new - old)[offset : offset + limit],
        removed_call_count=len(old - new),
        added_call_count=len(new - old),
        next_edit_offset=offset + limit
        if offset + limit < max(len(rows), len(old - new), len(new - old))
        else None,
        compatibility_proven=False,
    )


def compare(a, root, st, m, bindings, engine, extract, base):
    top = git._git(root, "rev-parse", "--show-toplevel").decode().removesuffix("\n")
    if Path(top).resolve() != root:
        raise ValueError("Git root required")
    head = git._ref(root, "HEAD")
    if a.diff:
        if a.diff.count("..") != 1:
            raise ValueError("expected BASE..HEAD")
        old, new = map(lambda v: git._ref(root, v), a.diff.split(".."))
        if new != head:
            raise ValueError("second revision must resolve to HEAD")
        mode = "committed"
    else:
        old = head
        new = ":index" if a.staged else ":working"
        mode = "staged" if a.staged else "working_tree"
    with cache._approved_selection(root, a.scope, expected_root_stat=st) as (_, fd, _, scopes):
        before = blobs(root, manifest(root, old, scopes))

        def current():
            if a.working_tree:
                return cache._collect(fd, scopes, graph_backend.SUPPORTED, allow_empty=True)
            return manifest(root, new, scopes)

        selection = current()
        after = selection if a.working_tree else blobs(root, selection)
        if not before and not after:
            raise ValueError("empty comparison scope")
        graphs = [build(root, fd, base, inputs, extract, m["checkout_id"]) for inputs in (before, after)]
        if git._ref(root, "HEAD") != head or current() != selection or not os.path.samestat(root.stat(), st):
            raise ValueError("Git comparison changed, retry")
    left, right = [bridge.Query(m, g, bindings) for g in graphs]
    changed = [p for p in sorted(set(before) | set(after)) if before.get(p) != after.get(p)]
    if len(changed) > 1000:
        raise ValueError("narrow change scope")
    related = set()
    entries = []
    for i, path in enumerate(changed):
        visible = a.offset <= i < a.offset + a.limit
        row = dict(
            file=path,
            status="added" if path not in before else "removed" if path not in after else "modified",
        )
        for key, query, data in [("before", left, before), ("after", right, after)]:
            if path in data:
                impact = query.impact(
                    path,
                    a.limit if visible else 1,
                    depth=a.depth or 1,
                    include_related=True,
                    direction=a.direction,
                    explain=a.explain and visible,
                )
                related.update(impact.pop("_related_feature_ids"))
                row[key] = impact
        if visible:
            entries.append(row)
    meta = dict(
        indexed=True,
        engine=engine,
        fingerprint=cache._fingerprint(after, engine),
        files=len(after),
        before_fingerprint=cache._fingerprint(before, engine),
    )
    result = dict(
        kind="comparison",
        selection=mode,
        base=old,
        head=new,
        entries=entries,
        changed_file_count=len(changed),
        offset=a.offset,
        next_offset=a.offset + a.limit if a.offset + a.limit < len(changed) else None,
        related_features=sorted(related)[: a.limit],
        related_feature_count=len(related),
        map_source="current_checkout",
        acceptance_proven=False,
        **edits(left, right, a.limit, a.offset),
    )
    return result, right, related, meta, sorted({w for g in graphs for w in g.get("warnings", [])})
