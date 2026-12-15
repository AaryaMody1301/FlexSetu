"""Run from a trusted extracted FlexSetu kit. Requires Python 3.12 and uv for setup."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def verify(root):
    manifest = json.loads((root / "manifest.json").read_bytes())
    wheel = f"flexsetu-{manifest['version']}-py3-none-any.whl"
    expected = {wheel, "requirements.txt", "start.py", "START.md", "pitch.html",
                "walkthrough.md", "phase7-summary.json", "phase7-critical.json", "phase7-runs.csv"}
    if Path(wheel).name != wheel or set(manifest["sha256"]) != expected:
        raise ValueError("Unexpected release inventory")
    for name in expected:
        path = root / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != manifest["sha256"][name]:
            raise ValueError("Release file missing or changed")
    return manifest


def environment():
    # Keep shell-specific provider, database and Python configuration out of the child.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("FLEXSETU_", "GOOGLE_", "GEMINI_", "PYTHON", "PG"))
           and k.upper() not in {"VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "UV_PYTHON"}}
    return {**env, "FLEXSETU_MODE": "offline", "UV_PYTHON_DOWNLOADS": "never"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify", action="store_true", help="Verify packaged files without installing.")
    group.add_argument("--check", action="store_true", help="Install if needed and run the short replay.")
    args = parser.parse_args()
    meta = verify(ROOT)
    print("Verified FlexSetu", meta["version"], "from", meta["commit"], flush=True)
    if args.verify:
        return 0
    env = environment()
    venv = ROOT / ".flexsetu"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    ready = venv / "kit.sha256"
    identity = hashlib.sha256((ROOT / "manifest.json").read_bytes()).hexdigest()
    if not venv.exists():
        if sys.version_info[:2] != (3, 12):
            raise ValueError("Use Python 3.12")
        subprocess.run(["uv", "--no-config", "venv", "--python", sys.executable, str(venv)],
                       cwd=ROOT, env=env, check=True)
        subprocess.run(["uv", "--no-config", "pip", "install", "--python", str(python),
                        "--require-hashes", "--only-binary", ":all:", "-r", "requirements.txt"],
                       cwd=ROOT, env=env, check=True)
        ready.write_text(identity, encoding="ascii")
    if venv.is_symlink() or ready.read_text(encoding="ascii") != identity:
        raise ValueError("Use a fresh extraction")
    option = "--json" if args.check else "--serve"
    return subprocess.call([str(python), "-I", "-m", "flexsetu", "showcase", option], cwd=ROOT, env=env)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
        sys.exit("Setup failed. Check the trusted archive, Python 3.12 and uv. Extract into a new folder.")
    except KeyboardInterrupt:
        sys.exit(130)
