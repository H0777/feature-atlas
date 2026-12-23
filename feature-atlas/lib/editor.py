"""Offline map editor. Proposes edits as a changes file and can never write by itself."""

import base64
import hashlib
import json

import precision
from editor_page import CSS, JS
from explorer import ascii_script

_RANK = {"high": 3, "medium": 2, "low": 1}

# Notices are raised in English. An unlisted one stays as it is rather than being hidden.
_ARABIC_NOTICES = {
    "Language plugins infer links within selected sources. Dynamic calls and external symbols may be missing.":
        "تستنتج إضافات اللغات الروابط داخل الملفات المختارة فقط، وقد تغيب الاستدعاءات الديناميكية والرموز الخارجية.",
    "Language plugins reported syntax errors. The graph is partial.":
        "أبلغت إضافات اللغات عن أخطاء في صياغة الكود، فالرسم البياني جزئي.",
    "Language plugins omitted ambiguous links.":
        "أغفلت إضافات اللغات الروابط الملتبسة.",
    "Call-site detail limited to 12000 sites. Narrow the scope for complete locations.":
        "تفاصيل مواضع الاستدعاء محدودة بعدد 12000 موضع. ضيّق النطاق لتظهر المواضع كاملة.",
    "Dart analyzer resolved only selected sources and SDK libraries; external packages and dynamic calls may be missing.":
        "حلّل محلل Dart الملفات المختارة ومكتبات SDK فقط، وقد تغيب الحزم الخارجية والاستدعاءات الديناميكية.",
    "Dart analyzer reported errors; the structural graph is partial.":
        "أبلغ محلل Dart عن أخطاء، فالرسم البنيوي جزئي.",
    "Dart uses Graphify's regex structural extractor, not a Dart AST; calls and imports can be incomplete.":
        "تحليل Dart هنا يعتمد على التعابير النمطية في Graphify لا على الشجرة النحوية، فقد تنقص الاستدعاءات والاستيرادات.",
    "Graphify did not extract every selected source file.":
        "لم يستخرج Graphify كل ملفات المصدر المختارة.",
    "Graphify reported syntax errors; the structural graph is partial.":
        "أبلغ Graphify عن أخطاء في صياغة الكود، فالرسم البنيوي جزئي.",
    "Graphify reported a structural extraction warning; some files may have no symbols.":
        "أبلغ Graphify عن تنبيه أثناء الاستخراج، وقد تبقى بعض الملفات بلا رموز.",
    "Semantic provider unavailable for part of the selected scope. Structural evidence retained.":
        "تعذّر استخدام المحلل الدلالي في جزء من النطاق المختار، وأُبقيت الأدلة البنيوية.",
    "Edges with ambiguous upstream identifiers were omitted.":
        "أُغفلت الروابط التي جاءت من أداة التحليل بمعرّفات ملتبسة.",
    "An extractor diagnostic was withheld; some structural evidence may be incomplete.":
        "حُجب تشخيص صادر عن أداة الاستخراج، وقد تكون بعض الأدلة البنيوية ناقصة.",
    "Missing source files for recorded features. See map.missing_sources and health.":
        "بعض ملفات المصدر المسجّلة للميزات مفقودة. راجع map.missing_sources والأمر health.",
    "Some explicit bindings disagree with the map. Review unmatched_bindings.":
        "بعض الربط الصريح يخالف الخريطة. راجع unmatched_bindings.",
}
# This one ends with the reason from the failed read.
_LAYOUT_IGNORED = "Saved box positions were ignored: "


def notice(text, language):
    if language != "ar":
        return text
    if text.startswith(_LAYOUT_IGNORED):
        return "أُهملت أماكن المربعات المحفوظة: " + text[len(_LAYOUT_IGNORED) :]
    return _ARABIC_NOTICES.get(text, text)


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


def render(document, language="en"):
    # The page is pure ASCII on purpose. Windows PowerShell re-encodes redirected
    # output, which would change the script and make its CSP hash block it.
    warnings = [notice(w, language) for w in document.get("warnings", [])]
    payload = dict(document["editor"], warnings=warnings)
    data = (
        json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    if len(data.encode()) > 16 << 20:
        raise ValueError("editor page too large, narrow the scope")
    script = ascii_script(JS)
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
