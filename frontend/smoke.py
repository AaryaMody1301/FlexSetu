"""Browser integration against Uvicorn and a disposable PostgreSQL workflow."""
from contextlib import redirect_stdout
from datetime import timedelta
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from psycopg import sql

from flexsetu.__main__ import main
from flexsetu.authorization import provision_principal
from flexsetu.consent import confirm_consent, prepare_consent
from flexsetu.database import Database
from flexsetu.importing import import_dataset
from flexsetu.workflow import inspect_recovery, propose_recovery
from flexsetu.workflow_demo import _future_fixture, _test_database


def cli(db, args):
    out = io.StringIO()
    with patch("flexsetu.workflow_cli.Database", return_value=db), redirect_stdout(out):
        result = main(args)
    assert result == 0
    return json.loads(out.getvalue())


def check(db, folder):
    db.migrate()
    with db.connect() as conn:
        now, buckets, dataset = _future_fixture(conn)
    import_dataset(db, dataset)
    planner = provision_principal(db, "planner", "planner")
    manager = provision_principal(db, "manager", "manager")
    credential = folder / "private.token"
    credential.touch(mode=0o600)
    credential.write_text(manager)
    proposal = propose_recovery(db, planner, {
        "snapshot": {"incident_id": "INC-SHORTAGE-001", "buckets": buckets},
        "hypothetical": {"A":{"minimum":20},"B":{"minimum":10},"C":{"minimum":30}},
    })
    key = proposal["plan_hash"]
    for oid in "ABC":
        actor = provision_principal(db, "mock-"+oid, "customer", "CUSTOMER-"+oid)
        challenge = prepare_consent(db, actor, key, oid, now+timedelta(minutes=5))
        confirm_consent(db, actor, challenge["challenge_id"], challenge["terms_hash"], True)
    auth = ["--credential-file", str(credential)]
    exported = cli(db, ["workflow-review", key, *auth])
    assert manager not in json.dumps(exported)
    review = folder / "review.json"
    review.write_text(json.dumps(exported))
    reviewed = folder / "reviewed.json"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    env = {k:v for k,v in os.environ.items() if not k.startswith(("FLEXSETU_", "GEMINI_", "GOOGLE_", "PG"))}
    env["FLEXSETU_MODE"] = "offline"
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "flexsetu.main:app",
        "--host", "127.0.0.1", "--port", port, "--log-level", "error"], env=env)
    try:
        subprocess.run(["node", "browser.mjs", port, review, reviewed], check=True, timeout=150, env=env)
    finally:
        server.terminate()
        server.wait(timeout=10)
    assert inspect_recovery(db, manager, key)["run"]["state"] == "AWAITING_APPROVAL"
    result = cli(db, ["workflow-approve-reviewed", str(reviewed), "--plan-hash", key, *auth])
    assert result["state"] == "APPROVED" and result["plan_hash"] == key
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"] == 0
    print("PASS authenticated PostgreSQL review export → browser → authenticated approval, no execution")


if __name__ == "__main__":
    os.environ["FLEXSETU_MODE"] = "offline"
    url = os.environ["FLEXSETU_TEST_DATABASE_URL"]
    admin = _test_database(url)
    os.environ["FLEXSETU_DATABASE_URL"] = url
    schema = "fs_ui_" + uuid4().hex
    with admin.connect() as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        with TemporaryDirectory() as folder:
            check(Database(url, schema), Path(folder))
    finally:
        with admin.connect() as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
