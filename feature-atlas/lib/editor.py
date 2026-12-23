"""Offline map editor. Proposes edits as a changes file and can never write by itself."""

import base64
import hashlib
import json

import precision
from editor_page import CSS, JS

_RANK = {"high": 3, "medium": 2, "low": 1}


def _code(q):
    """Files behind the mapped features, with links between those files only."""
    targets = {
        fid: [
            dict({k: row[k] for k in ("file", "label", "line") if k in row}, found=bool(ids)) for row, ids in rows
        ]
        for fid, rows in q._targets.items()
    }
    mapped = {row["file"] for rows in targets.values() for row in rows}
    links = {}
    for i, (a, b, relation, _) in enumerate(q.edges):
        left, right = q.nodes[a]["file"], q.nodes[b]["file"]
        if relation == "contains" or left == right or not {left, right} <= mapped:
            continue
        item = links.setdefault((left, right, relation), dict(count=0, strength="low"))
        item["count"] += 1
        strength = precision.evidence(q, i)["strength"]
        if _RANK.get(strength, 0) > _RANK[item["strength"]]:
            item["strength"] = strength
    return dict(targets=targets, links=[[*key, v["count"], v["strength"]] for key, v in sorted(links.items())])


def model(q, map_path, nodes=None):
    m = q.map
    return dict(
        project=m["project"],
        map=map_path,
        revision=m["revision"],
        map_digest=m["map_digest"],
        features=m["features"],
        anchors=m["anchors"],
        missing=m.get("missing_sources", []),
        layout=nodes,
        files=sorted(q.files),
        code=_code(q) if q.indexed else None,
    )


def _ascii_script(text):
    # Every non-ASCII character in the script sits inside a string literal or comment.
    units = text.encode("utf-16-be")
    codes = (int.from_bytes(units[i : i + 2], "big") for i in range(0, len(units), 2))
    return "".join(chr(c) if c < 128 else f"\\u{c:04x}" for c in codes)


def render(document, language="en"):
    # The page is pure ASCII on purpose. Windows PowerShell re-encodes redirected
    # output, which would change the script and make its CSP hash block it.
    payload = dict(document["editor"], warnings=document.get("warnings", []))
    data = (
        json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    if len(data.encode()) > 16 << 20:
        raise ValueError("editor page too large, narrow the scope")
    script = _ascii_script(JS)
    sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    lang, direction = ("ar", "rtl") if language == "ar" else ("en", "ltr")
    return f"""<!doctype html><html lang="{lang}" dir="{direction}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{sha}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Feature Atlas &#183; Editor</title><style>{CSS}</style></head>
<body><header><div class="brand"><b class="logo">FA</b><span>Feature Atlas</span></div><bdi id="project"></bdi><button id="review" class="primary"></button></header>
<div id="tools" role="toolbar"></div><div id="notes"></div>
<main><div id="canvas"><div id="stage" dir="ltr"><svg id="wires" aria-hidden="true"></svg><div id="nodes"></div></div><p id="hint"></p></div><aside id="panel"></aside></main>
<dialog id="dialog"></dialog><div id="live" role="status"></div><datalist id="files"></datalist>
<script type="application/json" id="payload">{data}</script><script>{script}</script></body></html>"""
