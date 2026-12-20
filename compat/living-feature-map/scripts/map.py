"""Forward the original CLI to the trusted standalone Feature Atlas map engine."""
import os
from pathlib import Path
import sys


def main():
    default = Path.home() / '.hermes/local-tools/feature-atlas/release/scripts/map.py'
    target = Path(os.environ.get('FEATURE_ATLAS_MAP_CLI', str(default)))
    if not target.is_absolute() or not target.is_file() or target.samefile(__file__):
        sys.exit('Set FEATURE_ATLAS_MAP_CLI to the absolute path of the verified '
                 'Feature Atlas scripts/map.py outside this project.')
    # Preserve cwd, stdin, stdout, exit status and the v1 token protocol.
    command = [sys.executable, '-IB', str(target), *sys.argv[1:]]
    if os.name == 'nt':
        # Wait for completion and propagate errors to Windows callers.
        import subprocess
        sys.exit(subprocess.run(command).returncode)
    os.execv(sys.executable, command)


if __name__ == '__main__':
    main()
