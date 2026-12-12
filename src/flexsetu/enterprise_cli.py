"""Explicit local Enterprise preparation. No cloud command is implemented."""
import asyncio
import json
import os
from pathlib import Path
import stat

from flexsetu.database import Database
from flexsetu.enterprise_config import readiness, registration_artifact
from flexsetu.workflow_cli import _read


def add_commands(commands):
    commands.add_parser("enterprise-status",help="Report blocked hosted gates without importing cloud SDKs.")
    artifact=commands.add_parser("enterprise-registration-artifact",help="Print a non-executing registration request from resource references.")
    artifact.add_argument("path",type=Path)
    bind=commands.add_parser("enterprise-bind",help="Trusted local administrator binding of one subject to explicit incidents.")
    bind.add_argument("path",type=Path)
    revoke=commands.add_parser("enterprise-revoke-binding",help="Trusted local administrator identity binding revocation.")
    revoke.add_argument("binding_id")
    for command in ("enterprise-tool","enterprise-agent-lab"):
        p=commands.add_parser(command,help="Run local authenticated read/calculation tools; no external inference.")
        p.add_argument("path",type=Path)
        p.add_argument("--verifier-file",type=Path,required=True)
        p.add_argument("--identity-token-file",type=Path,required=True)
    commands.add_parser("enterprise-demo",help="Isolated test-schema signed-identity/real-tool/controlled-ADK demonstration.")


def _input(path):
    # The common file reader already limits JSON, depth/parser exceptions and
    # rejects nonregular files; Enterprise requests use a smaller admitted size.
    data=_read(path)
    if len(json.dumps(data,allow_nan=False).encode("utf-8"))>16384:
        raise ValueError("Enterprise input exceeds 16 KiB.")
    return data


def _identity_token(path):
    fd=os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0))
    try:
        info=os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or not 1<=info.st_size<=16384
                or os.name=="posix" and (stat.S_IMODE(info.st_mode)&0o077 or info.st_uid!=os.getuid())):
            raise ValueError("Identity token file must be private to its local owner.")
        with os.fdopen(fd,"r",encoding="ascii",closefd=False) as handle:
            token=handle.read(16385).strip()
        if len(token)>16384:
            raise ValueError("Identity token size limit exceeded.")
        return token
    finally:
        os.close(fd)


def execute(args):
    if args.command=="enterprise-status":
        return readiness()
    if args.command=="enterprise-registration-artifact":
        return registration_artifact(_input(args.path))
    if args.command=="enterprise-demo":
        from flexsetu.enterprise_demo import run_demo
        url=os.environ.get("FLEXSETU_TEST_DATABASE_URL")
        if not url:
            raise ValueError("Enterprise demonstration requires a dedicated local _test database.")
        return run_demo(url)
    url=os.environ.get("FLEXSETU_DATABASE_URL")
    if not url:
        raise ValueError("Set a local PostgreSQL database first.")
    db=Database(url)
    from flexsetu.enterprise_identity import bind_subject,revoke_binding,PinnedOidcVerifier
    if args.command=="enterprise-bind":
        data=_input(args.path)
        expected={"issuer","subject","audience","principal_id","incident_ids"}
        if not isinstance(data,dict) or set(data)!=expected:
            raise ValueError("Invalid identity binding fields.")
        return {"binding_id":bind_subject(db,**data),"hosted_identity_verified":False}
    if args.command=="enterprise-revoke-binding":
        return revoke_binding(db,args.binding_id)
    verifier_data=_input(args.verifier_file)
    if (not isinstance(verifier_data,dict) or set(verifier_data)-{"issuer","audience","certificates","max_age_seconds"}
            or not {"issuer","audience","certificates"}<=set(verifier_data)):
        raise ValueError("Invalid pinned verifier configuration.")
    verifier=PinnedOidcVerifier(**verifier_data)
    from flexsetu.enterprise_tools import ToolSession
    session=ToolSession(db,_identity_token(args.identity_token_file),verifier)
    try:
        data=_input(args.path)
        if args.command=="enterprise-tool":
            if not isinstance(data,dict) or set(data)!={"name","payload"}:
                raise ValueError("Invalid Enterprise tool request fields.")
            return {"mode":"local_tool_execution","enterprise_connected":False,
                    "external_inference_performed":False,"result":session.call(data["name"],data["payload"])}
        if not isinstance(data,dict) or set(data)!={"calls"}:
            raise ValueError("Invalid controlled ADK lab request.")
        from flexsetu.enterprise_agent import run_scripted_agent
        return asyncio.run(run_scripted_agent(session,data["calls"]))
    finally:
        session.close()
