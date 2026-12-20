"""Single-purpose LSP client inside an offline, ephemeral container. No host paths."""

import itertools
import json
from pathlib import Path
import signal
import subprocess
import sys
import time


def send(pipe, **fields):
    data = json.dumps(dict(jsonrpc="2.0", **fields)).encode()
    pipe.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
    pipe.flush()


def read(pipe):
    size = None
    for _ in range(16):
        line = pipe.readline(4096)
        if not line:
            raise ValueError("server terminated")
        if line == b"\r\n":
            break
        if line.lower().startswith(b"content-length:"):
            size = int(line.partition(b":")[2])
    if not size or not 0 < size <= 4194304:
        raise ValueError("invalid server response")
    return json.loads(pipe.read(size))


def run(command, files, queries, base=Path("/tmp/work")):
    # Rust source snapshots intentionally exclude Cargo manifests and build scripts.
    # Use standalone crate roots, without invoking cargo, macros or project commands.
    rust = command[0] == "rust-analyzer"
    options = {}
    if rust:
        crates = [dict(root_module=str(base / path), deps=[], edition="2021") for path in sorted(files)]
        options["initializationOptions"] = dict(
            linkedProjects=[dict(crates=crates)],
            cargo=dict(buildScripts=dict(enable=False)),
            procMacro=dict(enable=False),
            checkOnSave=False,
        )
    uri = base.as_uri()
    proc = subprocess.Popen(
        command, cwd=base, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    ids = itertools.count()

    def request(method, params):
        rid = next(ids)
        send(proc.stdin, method=method, params=params, id=rid)
        while True:
            packet = read(proc.stdout)
            if "method" in packet:
                if "id" in packet:
                    result = None
                    if packet["method"] == "workspace/configuration":
                        result = [{} for _ in packet["params"]["items"]]
                    elif packet["method"] == "workspace/applyEdit":
                        result = {"applied": False}
                    send(proc.stdin, id=packet["id"], result=result)
            elif packet.get("id") == rid:
                if "error" in packet:
                    raise ValueError("LSP request failed")
                return packet.get("result")

    try:
        cap = request(
            "initialize",
            dict(
                processId=None,
                **options,
                rootUri=uri,
                workspaceFolders=[dict(uri=uri, name="source")],
                capabilities={
                    "general": {"positionEncodings": ["utf-16"]},
                    "textDocument": {"definition": {}},
                },
            ),
        )
        if cap["capabilities"].get("positionEncoding", "utf-16") != "utf-16" or cap["capabilities"].get(
            "definitionProvider"
        ) in (None, False):
            raise ValueError("no definitions")
        send(proc.stdin, method="initialized", params={})
        paths = {}
        for path, lang in files.items():
            doc = (base / path).as_uri()
            paths[doc] = path
            send(
                proc.stdin,
                method="textDocument/didOpen",
                params={
                    "textDocument": dict(uri=doc, languageId=lang, version=1, text=(base / path).read_text())
                },
            )
        found = []
        for i, path, line, col in queries:
            params = dict(textDocument={"uri": (base / path).as_uri()}, position=dict(line=line, character=col))
            answer = request("textDocument/definition", params)
            if rust and not found and i == queries[0][0]:
                # The initial index may still be loading after didOpen.
                for delay in (0.1, 0.3, 0.6, 1.0):
                    if answer:
                        break
                    time.sleep(delay)
                    answer = request("textDocument/definition", params)
            if isinstance(answer, dict):
                answer = [answer]
            if answer and len(answer) == 1:
                item = answer[0]
                dst = paths.get(item.get("uri") or item.get("targetUri"))
                if dst:
                    pt = (item.get("targetSelectionRange") or item["range"])["start"]
                    found.append([i, dst, pt["line"] + 1, pt["character"]])
        return found
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()
        proc.stdin.close()


if __name__ == "__main__":
    signal.alarm(100)
    data = json.load(sys.stdin)
    base = Path("/tmp/work")
    base.mkdir()
    for name, content in data["files"].items():
        p = base / name
        if not p.is_relative_to(base) or ".." in p.parts:
            raise ValueError("invalid path")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    result = {}
    for name, request in data["jobs"].items():
        try:
            result[name] = run(*request)
        except Exception:
            result[name] = None
    print(json.dumps(result))
