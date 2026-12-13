"""Explicit local administrative and authenticated Phase 4 CLI operations."""
import json
import os
from pathlib import Path
import stat

from flexsetu.database import Database
from flexsetu.importing import _no_duplicate_keys


def add_commands(commands):
    provision = commands.add_parser("workflow-principal", help="Trusted local credential provisioning; writes a private new file.")
    provision.add_argument("principal_id")
    provision.add_argument("role", choices=("customer", "planner", "manager", "worker"))
    provision.add_argument("--customer-id")
    provision.add_argument("--token-file", type=Path, required=True)
    revoke = commands.add_parser("workflow-principal-revoke", help="Trusted local administrator credential revocation.")
    revoke.add_argument("principal_id")
    for name in ("propose", "consent-prepare", "consent-confirm", "consent-revoke", "approve", "approve-reviewed", "commit"):
        p = commands.add_parser("workflow-"+name, help="Authenticated local operation from strict JSON; no model authority.")
        p.add_argument("path", type=Path)
        if name == "approve-reviewed":
            p.add_argument("--plan-hash", required=True, help="Expected plan hash from trusted workflow output.")
        p.add_argument("--credential-file", type=Path, required=True)
    for name in ("inspect", "review", "monitor", "replan", "reconcile"):
        p = commands.add_parser("workflow-"+name, help="Inspect/revalidate one exact local workflow reference.")
        p.add_argument("reference")
        p.add_argument("--credential-file", type=Path, required=True)
    dispatch = commands.add_parser("workflow-dispatch", help="Dispatch one durable event to the local simulated ERP only.")
    dispatch.add_argument("--credential-file", type=Path, required=True)
    dispatch.add_argument("--simulate", choices=("accept", "transient", "permanent", "timeout_before", "timeout_after", "unknown"), default="accept")
    demo = commands.add_parser("workflow-demo", help="Isolated synthetic test-schema demonstration, never application records.")
    demo.add_argument("--case", choices=("normal", "revoked-before-commit", "cancelled-before-commit", "timeout-after", "permanent", "transient", "replan"), default="normal")
    commands.add_parser("workflow-evaluate", help="Run all bounded synthetic local workflow failure demonstrations.")


def _read(path):
    fd = os.open(path, os.O_RDONLY | getattr(os,"O_NONBLOCK",0))
    with os.fdopen(fd,"r",encoding="utf-8") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>262144:
            raise ValueError("Workflow JSON must be a regular file up to 256 KiB.")
        payload = handle.read(262145)
        if len(payload.encode("utf-8"))>262144:
            raise ValueError("Workflow JSON exceeds 256 KiB.")
    def reject_constant(value):
        raise ValueError("Nonfinite JSON number.")
    return json.loads(payload, object_pairs_hook=_no_duplicate_keys,
                      parse_constant=reject_constant)


def _credential(path):
    # A CLI path is trusted local input, but never follow a symlink or read an
    # unbounded/private-system file accidentally. Credentials are not arguments.
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "r", encoding="ascii") as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_size>128 or info.st_size<1
                or os.name=="posix" and (stat.S_IMODE(info.st_mode)&0o077 or info.st_uid!=os.getuid())):
            raise ValueError("Credential file must be private to its local owner.")
        return handle.read(129).strip()


def _new_credential_file(path, provision):
    # Reserve the path before provisioning so accidental reuse does not create
    # an unreachable live credential. New file, owner-only, no overwrite.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        token = provision()
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            fd = None
            handle.write(token+"\n")
        return {"credential_file_created": True, "credential_returned": False}
    except BaseException:
        if fd is not None:
            os.close(fd)
        path.unlink(missing_ok=True)
        raise


def execute(args):
    if args.command in {"workflow-demo", "workflow-evaluate"}:
        from flexsetu.workflow_demo import evaluate_workflows, run_workflow_demo
        url = os.environ.get("FLEXSETU_TEST_DATABASE_URL")
        if not url:
            raise ValueError("Workflow demonstrations require a dedicated local _test database.")
        return (run_workflow_demo(url, args.case) if args.command=="workflow-demo" else evaluate_workflows(url))
    url = os.environ.get("FLEXSETU_DATABASE_URL")
    if not url:
        raise ValueError("Set a local PostgreSQL database first.")
    db = Database(url)
    if args.command=="workflow-principal":
        from flexsetu.authorization import provision_principal
        return _new_credential_file(args.token_file,
            lambda: provision_principal(db, args.principal_id, args.role, args.customer_id))
    if args.command=="workflow-principal-revoke":
        from flexsetu.authorization import revoke_principal
        return revoke_principal(db, args.principal_id)
    token = _credential(args.credential_file)
    from flexsetu import consent, workflow
    from flexsetu.outbox import SimulatedERP, dispatch_one, reconcile_one
    if args.command=="workflow-dispatch":
        return dispatch_one(db, token, SimulatedERP(db, (args.simulate,)))
    if args.command=="workflow-reconcile":
        return reconcile_one(db, token, args.reference)
    if args.command=="workflow-review":
        from flexsetu.review import export_review
        return export_review(db, token, args.reference)
    references = {"workflow-inspect": workflow.inspect_recovery,
                  "workflow-monitor": workflow.monitor_recovery, "workflow-replan": workflow.replan_recovery}
    if args.command in references:
        return references[args.command](db, token, args.reference)
    data = _read(args.path)
    if args.command=="workflow-propose":
        return workflow.propose_recovery(db, token, data)
    if args.command=="workflow-approve-reviewed":
        from flexsetu.review import approve_reviewed
        return approve_reviewed(db, token, data, args.plan_hash)
    if args.command=="workflow-approve":
        return workflow.approve_recovery(db, token, data)
    if args.command=="workflow-commit":
        return workflow.commit_recovery(db, token, data)
    # Explicit field sets prevent silent extra authorizing fields/actor labels.
    expected = {"workflow-consent-prepare": {"plan_hash", "order_id", "expires_at"},
                "workflow-consent-confirm": {"challenge_id", "terms_hash", "accepted"},
                "workflow-consent-revoke": {"consent_id"}}
    if not isinstance(data,dict) or set(data)!=expected.get(args.command):
        raise ValueError("Invalid consent operation fields.")
    if args.command=="workflow-consent-prepare":
        return consent.prepare_consent(db, token, data["plan_hash"], data["order_id"], data["expires_at"])
    if args.command=="workflow-consent-confirm":
        return consent.confirm_consent(db, token, data["challenge_id"], data["terms_hash"], data["accepted"])
    return consent.revoke_consent(db, token, data["consent_id"])
