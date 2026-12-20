"""Small, inspectable ground truth. Evaluate complete named caller sets, including negatives."""

from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import analyzers

# Language, suffix, source, expected name -> target set. Empty sets are negative controls.
SAMPLES = {
    "python": (
        "py",
        "def send(): pass\ndef log(): pass\ndef book():\n send()\n log()\ndef shadow(send): send()\n",
    ),
    "typescript": (
        "ts",
        "function send(){} function log(){} function book(){send(); log()} function shadow(send:()=>void){send()}",
    ),
    "javascript": (
        "js",
        "function send(){} function log(){} function book(){send(); log()} function shadow(send){send()}",
    ),
    "java": (
        "java",
        "class Demo {void send(){} void log(){} void book(){send();log();} void shadow(Runnable send){send.run();}}",
    ),
    "kotlin": (
        "kt",
        "fun send() {}\nfun log() {}\nfun book() { send(); log() }\nfun shadow(send: () -> Unit) { send() }\n",
    ),
    "swift": (
        "swift",
        "func send() {}\nfunc log() {}\nfunc book(){ send(); log() }\nfunc shadow(_ send: () -> Void) { send() }\n",
    ),
    "rust": ("rs", "fn send(){} fn log(){} fn book(){send();log();} fn shadow(send:fn()){send();}"),
    "go": (
        "go",
        "package demo\nfunc send(){}\nfunc log(){}\nfunc book(){send();log()}\nfunc shadow(send func()){send()}\n",
    ),
    "dart": (
        "dart",
        "void send() {}\nvoid log() {}\nvoid book(){send(); log();}\nvoid shadow(void Function() send){send();}\n",
    ),
}
TARGETS = dict(precision=0.95, recall=0.9, binding_accuracy=0.98, false_discovery_rate=0.05)


def ratio(n, d):
    return round(n / d, 5) if d else None


def score(graph, cases):
    if not isinstance(cases, list) or not 1 <= len(cases) <= 1000:
        raise ValueError("expected 1..1000 labelled callers")
    nodes = {n["id"]: n for n in graph["nodes"]}

    def label(n):
        return n["file"] + "#" + n["label"].lstrip(".").removesuffix("()")

    qualified = {
        t
        for c in cases
        if isinstance(c, dict) and isinstance(c.get("to"), list)
        for t in c["to"]
        if isinstance(t, str) and "@" in t
    }

    def target(n):
        key = label(n)
        at = key + "@" + str(n.get("line"))
        return at if at in qualified else key

    available = defaultdict(list)
    for n in nodes.values():
        if n["kind"] != "file":
            available[label(n)].append(n)
            available[label(n) + "@" + str(n.get("line"))].append(n)
    found = defaultdict(set)
    for e in graph["edges"]:
        src = nodes[e["source"]]
        for key in (label(src), label(src) + "@" + str(src.get("line"))):
            found[key, e["relation"]].add(target(nodes[e["target"]]))
    summary = defaultdict(lambda: [0] * 9)
    problems = []
    seen = set()
    for row in cases:
        if not isinstance(row, dict) or set(row) - {"expected_line"} != {"from", "relation", "to"}:
            raise ValueError("each benchmark row needs from, relation and to")
        src, rel, want = row["from"], row["relation"], row["to"]
        if (
            rel not in ("calls", "instantiates", "inherits", "implements")
            or not isinstance(want, list)
            or len(want) > 100
            or any(not isinstance(x, str) or x.count("#") != 1 or len(x) > 600 for x in [src, *want])
            or (src, rel) in seen
            or len(set(want)) != len(want)
        ):
            raise ValueError("invalid or repeated benchmark case")
        seen.add((src, rel))
        lang = analyzers.BY_SUFFIX.get(Path(src.split("#")[0]).suffix, "other")
        line = row.get("expected_line")
        if "expected_line" in row and (type(line) is not int or line <= 0):
            raise ValueError("invalid declaration line")
        unique = len(available[src]) == 1
        resolved = unique and (line is None or available[src][0].get("line") == line)
        actual = found[src, rel] if unique else set()
        expected = set(want)
        missing, extra = sorted(expected - actual), sorted(actual - expected)
        if missing or extra or not resolved:
            problems.append(
                dict(
                    caller=src,
                    relation=rel,
                    missing=missing,
                    unexpected=extra,
                    unique_caller=unique,
                    expected_line=line,
                    binding_matched=resolved,
                )
            )
        for key in ("overall", lang + "/" + rel):
            values = [
                len(expected & actual),
                len(extra),
                len(missing),
                int(unique),
                1,
                int(not expected and not actual and resolved),
                int(not expected),
                int(resolved and line is not None),
                int(line is not None),
            ]
            summary[key] = [x + y for x, y in zip(summary[key], values)]

    def metrics(v):
        tp, fp, fn, bound, count, neg, neg_total, matched, checked = v
        return dict(
            cases=count,
            tp=tp,
            fp=fp,
            fn=fn,
            precision=ratio(tp, tp + fp),
            recall=ratio(tp, tp + fn),
            unique_caller_rate=ratio(bound, count),
            binding_accuracy=ratio(matched, checked),
            bindings_checked=checked,
            bindings_matched=matched,
            false_discovery_rate=ratio(fp, tp + fp),
            negatives=neg_total,
            correct_negatives=neg,
        )

    overall = metrics(summary["overall"])
    checks = {
        key: (
            None
            if overall[key] is None
            else (overall[key] <= goal if key == "false_discovery_rate" else overall[key] >= goal)
        )
        for key, goal in TARGETS.items()
    }
    return dict(
        checks=checks,
        metrics={k: metrics(v) for k, v in sorted(summary.items())},
        failures=problems[:50],
        failure_count=len(problems),
        targets=TARGETS,
        scope="labelled callers only",
    )


def benchmark():
    import dart_backend

    engine, extract = analyzers.select(["auto"])
    skipped = [] if dart_backend.available() else ["dart"]
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "fixture"
        cases = []
        paths = []

        def add(file, body, expect, lines=None):
            path = root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
            paths.append(file)
            for caller, targets in expect.items():
                cases.append(
                    {
                        **({"expected_line": lines[caller]} if lines else {}),
                        "from": file + "#" + caller,
                        "relation": "calls",
                        "to": [t if "#" in t else file + "#" + t for t in targets],
                    }
                )

        for lang, (suffix, code) in SAMPLES.items():
            if lang not in skipped:
                add(
                    lang + "/Demo." + suffix,
                    code,
                    dict(book=["send", "log"], shadow=[]),
                    {name: code[: code.index(name + "(")].count("\n") + 1 for name in ("book", "shadow")},
                )
        add("booking/notices.py", "def send_notice():\n    return True\n", {})
        add(
            "booking/booking.py",
            "from .notices import send_notice\n\ndef confirm_booking():\n    return send_notice()\n",
            dict(confirm_booking=["booking/notices.py#send_notice"]),
            dict(confirm_booking=3),
        )
        add("pkg/core.ts", "export function commit() {}", {})
        add(
            "pkg/ui.js",
            "import {commit as persist} from './core'; export function save(){persist()}",
            dict(save=["pkg/core.ts#commit"]),
        )
        add(
            "inject.py",
            "class Mail:\n def deliver(self): pass\nclass Fake:\n def deliver(self): pass\ndef submit(p: Mail): p.deliver()\ndef unknown(p): p.deliver()\n",
            dict(submit=["deliver@2"], unknown=[]),
            dict(submit=5, unknown=6),
        )
        add(
            "other.py",
            'def log(): pass\ndef send(): pass\ndef callback(x): getattr(x,"send")()',
            dict(callback=[]),
        )
        add("partial.py", "def valid(): pass\ndef call(): valid()\ndef incomplete(", dict(call=["valid"]))
        add(
            "factory.py",
            "class Sender:\n def deliver(self): pass\ndef build() -> Sender: return Sender()\ndef checkout(): build().deliver()\n",
            dict(checkout=["build", "deliver"]),
        )
        add(
            "factory.ts",
            "class Sender { deliver(){} } function build(): Sender {return new Sender()} function checkout(){build().deliver()}",
            dict(checkout=["build", "deliver"]),
        )
        add(
            "api.py",
            Path(__file__).with_name("plugin_api.py").read_text(),
            dict(ident=["text"], typename=["field", "first", "ident"]),
        )
        graph, facts, _ = extract.incremental(root, paths, {})
        warm = extract.incremental(root, list(reversed(paths)), facts)[0]
        changed = root / "booking/booking.py"
        changed.write_text(changed.read_text().replace("return send_notice()", "return True"))
        edited = extract.incremental(root, paths, facts)[0]
        clean = extract(root, paths)
        return dict(
            engine=engine,
            skipped=skipped,
            files=len(paths),
            repeat_equal=graph == warm,
            edited_equals_clean=edited == clean,
            edit_detected=edited != graph,
            **score(graph, cases),
        )


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
