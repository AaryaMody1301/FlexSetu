"""Trusted local operations: python -m flexsetu {migrate,seed,reserve}."""
import argparse
import json
import os
from pathlib import Path
import sys

import psycopg
from pydantic import ValidationError

from flexsetu.config import validate_mode
from flexsetu.database import Database
from flexsetu.errors import Conflict, InvalidReservation, MigrationError, NotFound
from flexsetu.importing import import_dataset, load_dataset
from flexsetu.reservations import reserve_stock


def calculation(args):
    from flexsetu.benchmark import compare, run_benchmark, write_reports
    from flexsetu.demo import demo_bundle
    from flexsetu.importing import _no_duplicate_keys
    from flexsetu.negotiation import rank_questions
    from flexsetu.optimizer import solve
    from flexsetu.planning import Scenario
    from flexsetu.planning_api import RankRequest
    from flexsetu.simulation import SimulationConfig, simulate
    from flexsetu.strategies import baseline

    def read(path):
        if path.stat().st_size>262144:
            raise ValueError("calculation input exceeds 256 KiB")
        return json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=_no_duplicate_keys)

    if args.command=="benchmark":
        report=run_benchmark(args.count,args.seed)
        paths=write_reports(report,args.output)
        return {key:report[key] for key in ("scenario_count","run_count","elapsed_seconds","aggregate","failure_cases")} | {"reports":[str(p) for p in paths]}
    bundle=demo_bundle()
    if args.command=="scenario": return bundle.scenario.model_dump(mode="json")
    if args.command in {"demo","compare"}:
        return compare(bundle.scenario,bundle.truth,bundle.questions,bundle.responses,budget=args.budget,seed=args.seed)
    if args.command=="rank-questions":
        request=RankRequest.model_validate(read(args.path)) if args.path else RankRequest(scenario=bundle.scenario,questions=bundle.questions)
        return [r.model_dump(mode="json") for r in rank_questions(request.scenario,request.questions,
            contacted=request.contacted,refused_customers=request.refused_customers)]
    scenario=Scenario.model_validate(read(args.path)) if args.path else bundle.scenario
    if args.command=="optimize":
        if args.hypothetical_demo:
            if args.path: raise ValueError("hypothetical demo requires default fixtures")
            scenario=Scenario.model_validate({**scenario.model_dump(),"hypothetical":bundle.truth})
        plan=solve(scenario) if args.strategy=="optimizer" else baseline(scenario,args.strategy)
        return plan.model_dump(mode="json")
    plan=solve(scenario)
    return simulate(plan,SimulationConfig(seed=args.seed,cancel_probability_bps=args.cancel_bps,
        delay_probability_bps=args.delay_bps)).model_dump(mode="json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FlexSetu local synthetic-data operations.")
    commands = parser.add_subparsers(dest="command", required=True)
    showcase = commands.add_parser("showcase", help="Replay the offline shortage, cancellation and refusal.")
    view = showcase.add_mutually_exclusive_group()
    view.add_argument("--json", action="store_true", help="Print the deterministic walkthrough report.")
    view.add_argument("--serve", action="store_true", help="Also serve the packaged workspace on loopback.")
    qualify = commands.add_parser("qualify", help="Run the offline Phase 7 corpus in a test DB.")
    qualify.add_argument("--output", type=Path, required=True)
    from flexsetu.workflow_cli import add_commands
    add_commands(commands)
    from flexsetu.enterprise_cli import add_commands as enterprise_commands
    enterprise_commands(commands)
    commands.add_parser("migrate", help="Apply missing database migrations; never reset data.")
    commands.add_parser("seed", help="Import a validated synthetic JSON dataset.").add_argument("path", type=Path)
    commands.add_parser("reserve", help="Create an internal stock hold from a JSON request.").add_argument("path", type=Path)
    commands.add_parser("scenario",help="Inspect the offline fixture planning scenario.")
    commands.add_parser("snapshot",help="Read PostgreSQL using a JSON horizon request.").add_argument("path",type=Path)
    optimize=commands.add_parser("optimize",help="Calculate an independently validated proposal.")
    optimize.add_argument("path",nargs="?",type=Path)
    optimize.add_argument("--strategy",choices=("optimizer","fcfs","priority"),default="optimizer")
    optimize.add_argument("--hypothetical-demo",action="store_true",help="Use full synthetic demo preferences; grants no consent.")
    simulation=commands.add_parser("simulate",help="Execute a proposal in the isolated SimPy twin.")
    simulation.add_argument("path",nargs="?",type=Path)
    simulation.add_argument("--seed",type=int,default=0)
    simulation.add_argument("--cancel-bps",type=int,default=0)
    simulation.add_argument("--delay-bps",type=int,default=0)
    rank=commands.add_parser("rank-questions",help="Rank bounded hypothetical questions.")
    rank.add_argument("path",nargs="?",type=Path)
    for name in ("demo","compare"):
        comparison=commands.add_parser(name,help="Compare policies on the published synthetic demonstration.")
        comparison.add_argument("--seed",type=int,default=0)
        comparison.add_argument("--budget",type=int,default=3)
    benchmark=commands.add_parser("benchmark",help="Run a bounded paired synthetic corpus and save JSON/CSV.")
    benchmark.add_argument("--count",type=int,default=100)
    benchmark.add_argument("--seed",type=int,default=20261202)
    benchmark.add_argument("--output",type=Path,default=Path("artifacts/benchmark"))
    voice_demo=commands.add_parser("voice-demo",help="Run the explicitly scripted Phase 3 confirmation demo.")
    voice_demo.add_argument("--refusal",action="store_true")
    commands.add_parser("voice-status",help="Inspect safe provider configuration without external requests.")
    commands.add_parser("voice-evaluate",help="Evaluate frozen replay contract agreement, not Gemini accuracy.")
    live_smoke=commands.add_parser("voice-live-smoke",help="One optional bounded real native-audio output test.")
    live_smoke.add_argument("--i-confirm-external-processing",action="store_true")
    live_smoke.add_argument("--input-pcm",type=Path,help="Authorized synthetic mono PCM16LE at 16kHz; never real customer speech.")
    live_smoke.add_argument("--seconds",type=int,default=30)
    live_smoke.add_argument("--max-output-bytes",type=int,default=500000)
    args = parser.parse_args(argv)
    try:
        validate_mode()
        if args.command == "showcase":
            from flexsetu.showcase import run
            return run(args)
        if args.command == "qualify":
            from flexsetu.qualification import qualify as run_qualification
            result = run_qualification(os.getenv("FLEXSETU_TEST_DATABASE_URL", ""), args.output)
            print(json.dumps(result, sort_keys=True))
            return 0 if result["passed"] else 1
        if args.command.startswith("enterprise-"):
            from flexsetu.enterprise_cli import execute
            result=execute(args)
            print(json.dumps(result,indent=2,sort_keys=True,default=str,allow_nan=False))
            return 1 if args.command=="enterprise-agent-lab" and not result.get("completed") else 0
        if args.command.startswith("workflow-"):
            from flexsetu.workflow_cli import execute
            result=execute(args)
            print(json.dumps(result,indent=2,sort_keys=True,default=str,allow_nan=False));return 0
        if args.command.startswith("voice-"):
            from flexsetu import voice_cli
            if args.command=="voice-demo":result=voice_cli.demo(args.refusal)
            elif args.command=="voice-evaluate":result=voice_cli.evaluate_replay()
            elif args.command=="voice-status":result=voice_cli.status()
            else:
                import asyncio
                result=asyncio.run(voice_cli.live_smoke(args.i_confirm_external_processing,args.input_pcm,args.seconds,args.max_output_bytes))
            print(json.dumps(result,indent=2,sort_keys=True,default=str,allow_nan=False));return 0
        if args.command not in {"migrate","seed","reserve","snapshot"}:
            result=calculation(args)
            print(json.dumps(result,indent=2,sort_keys=True,default=str,allow_nan=False))
            return 0
        url = os.environ.get("FLEXSETU_DATABASE_URL")
        if not url:
            raise ValueError("Set FLEXSETU_DATABASE_URL to a local PostgreSQL database first.")
        db = Database(url)
        if args.command == "migrate":
            result = {"applied_migrations": db.migrate()}
        elif args.command == "seed":
            result = import_dataset(db, load_dataset(args.path))
        elif args.command == "snapshot":
            from flexsetu.snapshot import SnapshotRequest, load_snapshot
            if args.path.stat().st_size>262144: raise ValueError("snapshot input too large")
            result=load_snapshot(db,SnapshotRequest.model_validate_json(args.path.read_bytes())).model_dump(mode="json")
        else:
            result = reserve_stock(db, json.loads(args.path.read_text(encoding="utf-8")))
    except ValidationError as exc:
        locations = [".".join(str(x) for x in e["loc"]) for e in exc.errors(include_input=False)]
        print("Invalid input fields: " + ", ".join(locations), file=sys.stderr)
        return 2
    except (Conflict, InvalidReservation, NotFound, MigrationError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except psycopg.Error:
        print("Database operation failed; no successful result was recorded. Check local setup.", file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError):
        print("Invalid local configuration or input file. Check the documented setup and JSON format.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
