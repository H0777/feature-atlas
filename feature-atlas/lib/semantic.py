"""Opt-in semantic providers. Only immutable local images on a local socket or named pipe."""

from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import analyzers

# Add a trusted definition provider here, never in the project.
PROVIDERS = {
    "python": ("pyright-langserver", "--stdio"),
    "ecma": ("typescript-language-server", "--stdio"),
    "rust": ("rust-analyzer",),
    "go": ("gopls",),
    "java": ("jdtls", "--jvm-arg=-Duser.home=/tmp", "-data", "/tmp/workspace"),
    "kotlin": ("kotlin-language-server",),
    "swift": ("sourcekit-lsp",),
}
WORKER = Path(__file__).with_name("semantic_worker.py")
FALLBACK = "Semantic provider unavailable for part of the selected scope. Structural evidence retained."


def invoke(image, payload):
    if not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise ValueError("use a full local image ID, sha256: followed by 64 lowercase hex digits")
    if os.name == "nt":
        paths = [Path(os.environ["ProgramFiles"]) / "Docker/Docker/resources/bin/docker.exe",
                 Path(os.environ["LOCALAPPDATA"]) / "Programs/DockerDesktop/resources/bin/docker.exe"]
        cli = next((p for p in paths if p.is_absolute() and p.is_file()), None)
        if not cli:
            raise ValueError("local Docker Desktop client unavailable")
        endpoint = "npipe:////./pipe/dockerDesktopLinuxEngine"
        cwd = str(cli.parent)
        env = {key: os.environ[key] for key in ("SystemRoot", "USERPROFILE", "LOCALAPPDATA")}
        env["PATH"] = str(Path(env["SystemRoot"]) / "System32")
    else:
        paths = [
            "/usr/bin/docker",
            "/usr/local/bin/docker",
            "/Applications/Docker.app/Contents/Resources/bin/docker",
        ]
        cli = next((p for p in paths if Path(p).is_file()), None)
        socket = next(
            (
                p
                for p in [
                    Path.home() / ".docker/run/docker.sock",
                    Path("/var/run/docker.sock"),
                    Path("/run/user") / str(os.getuid()) / "docker.sock",
                ]
                if p.is_socket()
            ),
            None,
        )
        if not cli or not socket:
            raise ValueError("local Docker socket or client unavailable")
        endpoint = "unix://" + str(socket)
        cwd = "/"
        env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home())}
    cmd = [
        cli,
        "--host",
        endpoint,
        "run",
        "-i",
        "--rm",
        "--pull=never",
        "--network=none",
        "--log-driver=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=2g",
        "--cpus=2",
        "--pids-limit=128",
        "--user=65534:65534",
        "--tmpfs=/tmp:rw,noexec,nosuid,size=256m",
        "--workdir=/tmp",
        "-e",
        "HOME=/tmp",
        "--entrypoint=python3",
        image,
        "-IBS",
        "-c",
        WORKER.read_text(encoding="utf-8"),
    ]
    output = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        input=json.dumps(payload, ensure_ascii=False).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=125,
    )
    if output.returncode or len(output.stdout) > 4 << 20:
        raise ValueError("semantic worker failed or exceeded bounds")
    return json.loads(output.stdout)


def units(line, col):
    return len(line.encode()[:col].decode().encode("utf-16-le")) // 2


def enrich(graph, inputs, image, strict):
    jobs, files, lines, group = {}, {}, {}, {}
    missing = set()
    for path, data in inputs.items():
        ext = Path(path).suffix.lower()
        lang = analyzers.BY_SUFFIX.get(ext)
        if lang == "dart":
            import dart_backend

            if not dart_backend.available():
                missing.add("dart")
            continue
        key = analyzers.PLUGINS[lang].family or lang if lang else None
        if key not in PROVIDERS or not image:
            missing.add(lang or "other")
            continue
        files[path] = data.decode()
        lines[path] = files[path].split("\n")
        group[path] = key
        jobs.setdefault(key, [PROVIDERS[key], {}, []])[1][path] = {
            ".tsx": "typescriptreact",
            ".jsx": "javascriptreact",
        }.get(ext, lang)
    sites = []
    targets = defaultdict(list)
    for n in graph["nodes"]:
        p = n["file"]
        if p not in group:
            continue
        if "column" in n:
            line = n["name_line"]
            col = units(lines[p][line - 1], n["column"])
            targets[p, line, col].append(n)
        for site in n.get("sites", []):
            if len(sites) >= 1024:
                if strict:
                    raise ValueError("semantic call limit exceeded, narrow scope")
                graph.setdefault("warnings", []).append(FALLBACK)
                return dict(
                    providers=[],
                    unavailable=sorted(set(jobs) | missing),
                    queried_sites=0,
                    resolved_sites=0,
                    verified_runtime=False,
                    reason="site_limit",
                )
            line = site["line"]
            col = units(lines[p][line - 1], site["column"])
            jobs[group[p]][2].append([len(sites), p, line - 1, col])
            sites.append((n, site))
    if missing and strict:
        raise ValueError(
            "semantic provider required for "
            + ", ".join(sorted(missing))
            + " (supply --semantic-image or install the Dart helper)"
        )
    result = {}
    ran = False
    if jobs:
        try:
            ran = True
            result = invoke(image, dict(files=files, jobs=jobs))
        except (ValueError, OSError, subprocess.SubprocessError):
            if strict:
                raise
    if not isinstance(result, dict):
        raise ValueError("invalid semantic result")
    confirmed = set()
    for key in jobs:
        if result.get(key) is None:
            missing.add(key)
            continue
        for i, p, line, col in result[key]:
            if (
                type(i) is not int
                or not 0 <= i < len(sites)
                or not isinstance(p, str)
                or type(line) is not int
                or type(col) is not int
            ):
                raise ValueError("invalid semantic provider response")
            src, site = sites[i]
            if group.get(p) != key or group[src["file"]] != key:
                raise ValueError("provider returned a location outside its inputs")
            options = targets[p, line, col]
            # A local variable or import alias is not necessarily a callable.
            if len(options) != 1:
                continue
            dst = options[0]
            if dst["kind"] not in ("method", "callable", "type"):
                continue
            relation = "instantiates" if dst["kind"] == "type" else "calls"
            site.update(target=dst["id"], relation=relation, reason="semantic_definition", provider=key)
            confirmed.add((src["id"], dst["id"], relation))
    if missing and strict:
        raise ValueError("semantic provider could not complete: " + ", ".join(sorted(missing)))
    if missing:
        graph.setdefault("warnings", []).append(FALLBACK)
    # Rebuild plugin calls from sites, including remaining unresolved structural
    # candidates. Keep Dart and Graphify edges and all non-call relationships.
    managed = {n["id"] for n, _ in sites}
    graph["edges"] = [
        e
        for e in graph["edges"]
        if e["source"] not in managed or e["relation"] not in ("calls", "instantiates")
    ]
    for edge in sorted({(n["id"], s["target"], s["relation"]) for n, s in sites if "target" in s}):
        graph["edges"].append(
            dict(
                source=edge[0],
                target=edge[1],
                relation=edge[2],
                confidence="EXTRACTED" if edge in confirmed else "INFERRED",
            )
        )
    return dict(
        providers=sorted(jobs.keys() - missing),
        unavailable=sorted(missing),
        queried_sites=len(sites) if ran else 0,
        resolved_sites=sum("provider" in s for _, s in sites),
        verified_runtime=False,
    )


def configure(mode, image, engine, builder):
    if mode not in ("auto", "semantic"):
        return engine, builder
    if image and not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise ValueError("expected immutable local Docker image ID")
    stamp = hashlib.sha256(
        Path(__file__).read_bytes() + WORKER.read_bytes() + repr((mode, image, engine)).encode()
    ).hexdigest()

    def call(root, files):
        graph = builder(root, files)
        graph["semantic"] = enrich(
            graph, {p: (root / p).read_bytes() for p in files}, image, mode == "semantic"
        )
        return graph

    return "atlas-semantic-v1/" + stamp, call
