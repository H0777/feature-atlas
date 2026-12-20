"""Exercise packaged adapters with real LSP processes on synthetic source only."""

from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import accuracy
import analyzers
import semantic


def verify(language, image):
    suffix, code = accuracy.SAMPLES[language]
    source = "Demo." + suffix
    _, analyze = semantic.configure("semantic", image, *analyzers.select(["auto"]))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / source).write_text(code, encoding="utf-8")
        graph = analyze(root, [source])
    provider = analyzers.PLUGINS[language].family or language
    print(language, graph["semantic"], flush=True)
    assert graph["semantic"]["providers"] == [provider]
    book = next(n for n in graph["nodes"] if n["label"].endswith("book()"))
    send = next(n for n in graph["nodes"] if n["label"].endswith("send()"))
    assert any(
        site.get("reason") == "semantic_definition"
        and site.get("provider") == provider
        and site.get("target") == send["id"]
        and site["name"] == "send"
        for site in book.get("sites", [])
    ), book.get("sites")
    print(language, "confirmed the exact local definition of send()")


if __name__ == "__main__":
    group, image = sys.argv[1:]
    for language in ("python", "typescript", "javascript") if group == "bundled" else (group,):
        verify(language, image)
