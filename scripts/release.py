"""Build a reproducible local-only judge kit from a committed Git tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
EPOCH = "1767225600"  # 2026-01-01 UTC. Fixed ZIP metadata, never a build timestamp.


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive(folder, target):
    with ZipFile(target, "x") as bundle:
        for file in sorted(folder.iterdir()):
            info = ZipInfo(file.name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, file.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)


def copy_wheel(source, target):
    # Setuptools copies the builder's file modes into wheel metadata. All
    # FlexSetu resources are non-executable. Keep bytes and RECORD intact.
    with ZipFile(source) as original, ZipFile(target, "x") as wheel:
        for item in original.infolist():
            data = original.read(item)
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            wheel.writestr(item, data)


def build(output):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    env = {**os.environ, "SOURCE_DATE_EPOCH": EPOCH, "PYTHONHASHSEED": "0",
           "FLEXSETU_MODE": "offline", "TZ": "UTC"}
    env.pop("VIRTUAL_ENV", None)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        src, kit = work / "src", work / "kit"
        kit.mkdir()
        # Never package ignored files, caches, .env, local credentials or stale compiled assets.
        snapshot = work / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(snapshot), commit], cwd=ROOT, check=True)
        with ZipFile(snapshot) as source:
            source.extractall(src)
        version = tomllib.loads((src / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        name = f"FlexSetu-{version}-local.zip"
        if (output / name).exists() or (output / (name + ".sha256")).exists():
            raise FileExistsError("Use a fresh release destination")
        def run(*args):
            subprocess.run(args, cwd=src, env=env, check=True)

        run("uv", "lock", "--check")
        npm = shutil.which("npm")
        if not npm:
            raise RuntimeError("npm is required")
        run(npm, "--prefix", "frontend", "ci", "--ignore-scripts", "--no-audit", "--no-fund")
        run(npm, "--prefix", "frontend", "run", "build")
        (work / "build.txt").write_text("setuptools==84.2.1\n", encoding="ascii")
        run("uv", "build", "--wheel", "--no-sources", "-b", str(work / "build.txt"), "-o", str(work / "dist"))
        wheel = kit / f"flexsetu-{version}-py3-none-any.whl"
        copy_wheel(work / "dist" / wheel.name, wheel)
        with ZipFile(wheel) as package:
            if package.testzip() is not None:
                raise ValueError("Damaged wheel")
            for resource in ("workspace_web/index.html", "workspace_web/workspace.js", "workspace_web/workspace.css",
                             "workspace_web/inter.woff2", "workspace_web/licenses.txt", "voice_web/voice.js",
                             "fixtures/shortage_001.json", "fixtures/phase1_shortage_001.json"):
                if not package.getinfo("flexsetu/" + resource).file_size:
                    raise ValueError("Missing package data")
        lock = subprocess.check_output(["uv", "export", "--frozen", "--no-dev", "--no-emit-project",
                                        "--no-header", "--no-annotate"], cwd=src, env=env, text=True)
        (kit / "requirements.txt").write_text(
            f"./{wheel.name} --hash=sha256:{digest(wheel)}\n" + lock, encoding="utf-8", newline="\n")
        for item in ("start.py", "START.md", "pitch.html", "walkthrough.md"):
            shutil.copyfile(src / "submission" / item, kit / item)
        for item in ("phase7-summary.json", "phase7-runs.csv", "phase7-critical.json"):
            shutil.copyfile(src / "docs" / "data" / item, kit / item)
        manifest = {"version": version, "commit": commit, "mode": "offline",
                    "sha256": {p.name: digest(p) for p in kit.iterdir() if p.is_file()}}
        (kit / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8", newline="\n")
        output.mkdir(parents=True, exist_ok=True)
        artifact = output / name
        archive(kit, artifact)
        checksum = digest(artifact)
        with (output / (name + ".sha256")).open("x", encoding="ascii", newline="\n") as fp:
            fp.write(f"{checksum}  {name}\n")
        print(f"Built {name} from {commit}  SHA-256 {checksum}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    build(parser.parse_args().output.resolve())
