"""Build a self-contained local worker, including the trusted SDK's library sources."""
from pathlib import Path
import argparse
import base64
import gzip
import json
import os
import subprocess

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sdk", type=Path, help="path to a trusted Dart SDK")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    sdk = args.sdk.expanduser().resolve(strict=True)
    dart = sdk / ('bin/dart.exe' if os.name == 'nt' else 'bin/dart')
    tool = root / '.dart_tool'
    tool.mkdir(exist_ok=True)
    home = tool / 'home'
    home.mkdir(exist_ok=True)
    env = dict(os.environ, HOME=str(home),
               PUB_CACHE=os.environ.get("PUB_CACHE", (str(Path(os.environ['LOCALAPPDATA']) / 'Pub/Cache') if os.name == 'nt' else str(Path.home() / '.pub-cache'))))
    def run(*cmd):
        subprocess.run([dart, '--disable-analytics', *cmd], cwd=root, env=env, check=True)
    run('pub', 'get', '--offline', '--enforce-lockfile')
    files = {'version': (sdk / 'version').read_text()}
    for item in sorted((sdk / 'lib').rglob('*')):
        if item.suffix in {'.dart', '.json', '.yaml'} and item.is_file() and not item.is_symlink():
            files[item.relative_to(sdk).as_posix()] = item.read_text(encoding="utf-8")
    data = base64.b64encode(gzip.compress(json.dumps(files).encode(), mtime=0)).decode()
    generated = tool / 'main.g.dart'
    suffix = '.exe' if os.name == 'nt' else ''
    temp = root / ('bin/atlas_dart.new' + suffix)
    try:
        generated.write_text("import '../bin/worker.dart';\n"
                             f"Future<void> main() => runWorker('{data}');\n")
        run('compile', 'exe', str(generated), '-o', str(temp))
        os.replace(temp, root / ('bin/atlas_dart' + suffix))
    finally:
        generated.unlink(missing_ok=True)
        temp.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
