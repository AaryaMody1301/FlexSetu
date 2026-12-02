"""Exercise installed CLI dispatch and reject invalid calculations without writes."""
import json
from pathlib import Path

import pytest

from flexsetu.__main__ import main


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE","offline")
    monkeypatch.delenv("FLEXSETU_DATABASE_URL",raising=False)


@pytest.mark.parametrize("args",[["scenario"],["optimize"],["optimize","--hypothetical-demo"],
    ["optimize","--strategy","fcfs"],["optimize","--strategy","priority"],
    ["simulate","--seed","7"],["rank-questions"],["compare","--budget","2"],["demo","--budget","0"]])
def test_offline_calculation_commands(args,capsys):
    assert main(args)==0
    output=json.loads(capsys.readouterr().out)
    assert output
    if isinstance(output,dict) and "authorized_for_execution" in output:
        assert output["authorized_for_execution"] is False


def test_cli_file_roundtrip_and_benchmark_reports(tmp_path,capsys):
    assert main(["scenario"])==0
    scenario=tmp_path/"scenario.json"; scenario.write_text(capsys.readouterr().out,encoding="utf-8")
    assert main(["optimize",str(scenario)])==0
    assert json.loads(capsys.readouterr().out)["validation"]["valid"]
    report_dir=tmp_path/"benchmark"
    assert main(["benchmark","--count","1","--seed","17","--output",str(report_dir)])==0
    report=json.loads(capsys.readouterr().out)
    assert report["scenario_count"]==1 and report["run_count"]==7
    assert all(Path(path).is_file() for path in report["reports"])
    assert json.loads((report_dir/"benchmark.json").read_text())["scenario_count"]==1
    assert len((report_dir/"benchmark.csv").read_text().splitlines())==8


@pytest.mark.parametrize("args",[["benchmark","--count","201"],["simulate","--seed","-1"],
    ["simulate","--cancel-bps","10001"],["compare","--budget","6"],["migrate"]])
def test_invalid_configuration_returns_failure_without_traceback(args,capsys):
    assert main(args)==2
    captured=capsys.readouterr()
    assert not captured.out and "Traceback" not in captured.err and captured.err


def test_bad_json_duplicate_keys_and_file_size(tmp_path,capsys):
    for text in ("{broken",'{"id":"A","id":"B"}'," "*262145):
        path=tmp_path/"invalid.json"; path.write_text(text,encoding="utf-8")
        assert main(["optimize",str(path)])==2
        captured=capsys.readouterr()
        assert not captured.out and "Traceback" not in captured.err


@pytest.mark.postgres
def test_preserved_phase1_cli_and_readonly_phase2_snapshot(seeded_db,monkeypatch,tmp_path,capsys):
    monkeypatch.setenv("FLEXSETU_DATABASE_URL",seeded_db.url)
    monkeypatch.setattr("flexsetu.__main__.Database",lambda _:seeded_db)
    fixture_root=Path(__file__).resolve().parents[1]/"fixtures"
    assert main(["migrate"])==0
    assert json.loads(capsys.readouterr().out)["applied_migrations"]==[]
    assert main(["seed",str(fixture_root/"phase1_shortage_001.json")])==0
    assert json.loads(capsys.readouterr().out)["replayed"]
    assert main(["reserve",str(fixture_root/"reservation_001.json")])==0
    held=json.loads(capsys.readouterr().out)
    assert sum(row["quantity"] for row in held["allocations"])==60
    request=tmp_path/"snapshot.json"
    request.write_text(json.dumps({"buckets":["2026-12-01T18:00:00Z","2026-12-02T18:00:00Z"]}),encoding="utf-8")
    assert main(["snapshot",str(request)])==0
    scenario=json.loads(capsys.readouterr().out)
    assert sum(lot["quantity"] for lot in scenario["supply"] if lot["status"]=="ON_HAND")==60
    assert sum(order["delivered"] for order in scenario["orders"])==0
    with seeded_db.connect() as connection:
        assert connection.execute("SELECT quantity FROM orders WHERE id='A'").fetchone()["quantity"]==40
        assert connection.execute("SELECT count(*) AS n FROM consents").fetchone()["n"]==0
