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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FlexSetu local synthetic-data operations.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="Apply missing database migrations; never reset data.")
    commands.add_parser("seed", help="Import a validated synthetic JSON dataset.").add_argument("path", type=Path)
    commands.add_parser("reserve", help="Create an internal stock hold from a JSON request.").add_argument("path", type=Path)
    args = parser.parse_args(argv)
    try:
        validate_mode()
        url = os.environ.get("FLEXSETU_DATABASE_URL")
        if not url:
            raise ValueError("Set FLEXSETU_DATABASE_URL to a local PostgreSQL database first.")
        db = Database(url)
        if args.command == "migrate":
            result = {"applied_migrations": db.migrate()}
        elif args.command == "seed":
            result = import_dataset(db, load_dataset(args.path))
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
