"""Local signed-identity and actual SDK/tool demonstration; never hosted proof."""
import asyncio
from datetime import timedelta
import json
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

from psycopg import sql

from flexsetu import __version__
from flexsetu.authorization import provision_principal
from flexsetu.database import Database
from flexsetu.enterprise_config import readiness
from flexsetu.importing import import_dataset
from flexsetu.workflow import propose_recovery
from flexsetu.workflow_demo import _future_fixture


def _signed_identity():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from google.auth import crypt,jwt
    except ImportError:
        raise RuntimeError("The optional live SDK extra is required for the local identity/ADK lab.") from None
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    private=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
    public=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    now=int(time.time())
    claims={"iss":"https://synthetic.flexsetu.invalid","aud":"flexsetu-local-contract-test",
            "sub":"synthetic-manager","iat":now,"exp":now+180}
    token=jwt.encode(crypt.RSASigner.from_string(private,key_id="synthetic-key"),claims).decode()
    return token,public,claims


def _counts(db):
    names=("orders","inventory","inventory_snapshots","reservations","order_revisions",
           "consents","consent_metadata","consent_revocations","workflow_plans","workflow_runs",
           "workflow_outbox","workflow_supply_claims","audit_events","enterprise_subject_bindings")
    with db.connect() as conn,conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        counts={name:conn.execute(sql.SQL("SELECT COUNT(*) AS n FROM {}").format(sql.Identifier(name))).fetchone()["n"]
                for name in names}
        originals=conn.execute("SELECT * FROM orders ORDER BY id").fetchall()
        inventory=conn.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id").fetchall()
        return counts,originals,inventory


def _run(db):
    from flexsetu.enterprise_agent import run_scripted_agent
    from flexsetu.enterprise_identity import PinnedOidcVerifier,bind_subject,revoke_binding
    from flexsetu.enterprise_tools import ToolSession
    from flexsetu.errors import Conflict
    with db.connect() as conn:
        _,buckets,dataset=_future_fixture(conn)
    import_dataset(db,dataset)
    planner=provision_principal(db,"enterprise-demo-planner","planner")
    provision_principal(db,"enterprise-demo-manager","manager")
    incident_id="INC-SHORTAGE-001"
    planning={"incident_id":incident_id,"buckets":[b.isoformat() for b in buckets]}
    hypothetical={"A":{"minimum":20},"B":{"minimum":10},"C":{"minimum":30}}
    stored=propose_recovery(db,planner,{"snapshot":planning,"hypothetical":hypothetical})
    token,public,claims=_signed_identity()
    verifier=PinnedOidcVerifier(claims["iss"],claims["aud"],{"synthetic-key":public})
    binding=bind_subject(db,claims["iss"],claims["sub"],claims["aud"],
                         "enterprise-demo-manager",[incident_id])
    before=_counts(db)
    session=ToolSession(db,token,verifier)
    try:
        summary=session.call("incident_summary",{"incident_id":incident_id})
        snapshot=session.call("planning_snapshot",planning)
        solved=session.call("solve_recovery",{**planning,"hypothetical":hypothetical})
        simulated=session.call("simulate_recovery",{"incident_id":incident_id,"plan_ref":solved["plan_ref"]})
        status=session.call("recovery_status",{"incident_id":incident_id,"plan_hash":stored["plan_hash"]})
        adk=asyncio.run(run_scripted_agent(session,[
            {"name":"incident_summary","arguments":{"incident_id":incident_id}},
            {"name":"recovery_status","arguments":{"incident_id":incident_id,"plan_hash":stored["plan_hash"]}},
        ]))
        rejected=[]
        for name,payload in (("commit_approved_plan",{"incident_id":incident_id}),
                             ("incident_summary",{"incident_id":"OTHER-INCIDENT"}),
                             ("incident_summary",{"incident_id":incident_id,"role":"manager"})):
            try:
                session.call(name,payload)
            except Conflict:
                rejected.append(name+":"+("scope" if payload.get("incident_id")=="OTHER-INCIDENT" else "input"))
            else:
                raise RuntimeError("A required local safety rejection did not occur.")
        after=_counts(db)
        if before!=after:
            raise RuntimeError("Read/calculation tools changed database records.")
        revoke_binding(db,binding)
        revoked_rejected=False
        try:
            session.call("incident_summary",{"incident_id":incident_id})
        except Conflict:
            revoked_rejected=True
        if not revoked_rejected or not adk["completed"]:
            raise RuntimeError("Local identity/SDK demonstration did not complete its expected checks.")
        first={o["id"]:sum(a["quantity"] for a in solved["plan"]["allocations"]
                           if a["order_id"]==o["id"] and a["arrival_bucket"]==0)
               for o in solved["plan"]["scenario"]["orders"]}
        return {"version":__version__,"synthetic":True,"status":"LOCAL_PREPARATION_VERIFIED",
            "phase_complete":False,"enterprise_connected":False,"external_inference_performed":False,
            "hosted_identity_verified":False,"identity_evidence":"Locally generated synthetic RS256 key and pinned issuer/audience, not a Google or Enterprise user.",
            "tools_exercised":["incident_summary","planning_snapshot","solve_recovery","simulate_recovery","recovery_status"],
            "incident_order_count":len(summary["orders"]),
            "snapshot_order_count":len(snapshot["scenario"]["orders"]),
            "solver_status":solved["plan"]["solver"]["status"],"independent_validation":solved["plan"]["validation"],
            "first_bucket_proposed_allocations":first,"actual_delivered_units":0,
            "simulation_performed":bool(simulated.get("simulation")),"stored_workflow_state":status["run"]["state"],
            "tool_calls_preserved_database_records":True,"safety_rejections":rejected,
            "revoked_binding_rejected":revoked_rejected,
            "adk_contract":{"mode":adk["mode"],"status":adk["status"],"completed":adk["completed"],
                            "tool_response_count":adk["tool_response_count"],"cleanup_completed":adk["cleanup_completed"],
                            "inference_performed":adk["inference_performed"],"sdk_versions":adk["sdk_versions"]},
            "readiness":readiness()}
    finally:
        session.close()


def run_demo(database_url):
    db=Database(database_url)
    if re.fullmatch(r"[a-z][a-z0-9_]*_test",urlsplit(database_url).path.removeprefix("/")) is None:
        raise ValueError("Use a dedicated local database ending in _test for the Enterprise demonstration.")
    schema="fs_enterprise_"+uuid4().hex
    isolated=Database(database_url,schema)
    created=False
    started=time.perf_counter()
    try:
        with db.connect() as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        created=True
        isolated.migrate()
        report=_run(isolated)
    finally:
        if created:
            assert re.fullmatch(r"fs_enterprise_[0-9a-f]{32}",schema)
            with db.connect() as conn:
                conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    report["isolated_schema_removed"]=True
    report["elapsed_seconds"]=time.perf_counter()-started
    return report
