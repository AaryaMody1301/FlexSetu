"""Judge kit integrity, isolation and consistency with published evidence."""
import csv
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

from scripts.release import archive, copy_wheel, digest
from submission.start import environment, verify


def test_archive_repeats_and_excludes_files_outside_kit(tmp_path):
    folder = tmp_path / "kit"
    folder.mkdir()
    (tmp_path / ".env").write_text("ignored")
    (folder / "first").write_text("demo")
    (folder / "second").write_text("test")
    first, second = tmp_path / "a.zip", tmp_path / "b.zip"
    archive(folder, first)
    (folder / "first").touch()
    archive(folder, second)
    assert digest(first) == digest(second)
    with ZipFile(first) as z:
        assert z.namelist() == ["first", "second"]
    with pytest.raises(FileExistsError):
        archive(folder, first)


def test_kit_detects_modified_missing_or_unexpected_contents(tmp_path):
    names = ["flexsetu-0.8.0-py3-none-any.whl", "start.py", "requirements.txt", "START.md",
             "pitch.html", "walkthrough.md", "phase7-summary.json", "phase7-critical.json", "phase7-runs.csv"]
    for name in names:
        (tmp_path / name).write_bytes(b"fixture")
    meta = {"version": "0.8.0", "sha256": {name: digest(tmp_path / name) for name in names}}
    (tmp_path / "manifest.json").write_text(json.dumps(meta))
    assert verify(tmp_path) == meta
    target = tmp_path / "requirements.txt"
    target.write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        verify(tmp_path)
    target.unlink()
    with pytest.raises(FileNotFoundError):
        verify(tmp_path)
    meta["sha256"]["../elsewhere"] = "unexpected"
    (tmp_path / "manifest.json").write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="inventory"):
        verify(tmp_path)


def test_launcher_environment_clears_inherited_settings(monkeypatch):
    for key in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "FLEXSETU_DATABASE_URL", "FLEXSETU_MODE",
                "FLEXSETU_TEST_DATABASE_URL", "PGPASSWORD", "VIRTUAL_ENV", "PYTHONPATH"):
        monkeypatch.setenv(key, "unused-test-setting")
    env = environment()
    assert "unused-test-setting" not in env.values()
    assert env["FLEXSETU_MODE"] == "offline"


def test_pitch_reports_actual_baseline_and_stronger_comparator():
    root = Path(__file__).resolve().parents[1]
    deck = (root / "submission/pitch.html").read_text(encoding="utf-8")
    with (root / "docs/data/phase7-runs.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    def losses(name):
        return {r["seed"]: int(r["weighted_unmet_minimum"]) for r in rows if r["strategy"] == name}
    baseline, candidate = losses("recorded_optimizer"), losses("flexsetu")
    assert baseline.keys() == candidate.keys()
    reduction = sum(v - candidate[k] for k, v in baseline.items() if v) / sum(baseline.values())
    assert f"{reduction:.2%}" in deck and f"{sum(v > 0 for v in baseline.values())} positive" in deck
    for data in (baseline, candidate, losses("priority_targeting")):
        assert f"{sum(data.values()):,}" in deck
    assert "offline" in deck.lower() and "Enterprise hosting is disabled" in deck


def test_wheel_hash_is_independent_of_builder_permissions(tmp_path):
    outputs = []
    for mode in (0o100600, 0o100644):
        source = tmp_path / f"{mode}.whl"
        item = ZipInfo("flexsetu/demo.py")
        item.external_attr = mode << 16
        with ZipFile(source, "x") as raw:
            raw.writestr(item, b"fixture")
        target = tmp_path / f"kit-{mode}.whl"
        copy_wheel(source, target)
        with ZipFile(target) as wheel:
            assert wheel.read(item.filename) == b"fixture"
            assert wheel.getinfo(item.filename).external_attr >> 16 == 0o100644
        outputs.append(digest(target))
    assert outputs[0] == outputs[1]
