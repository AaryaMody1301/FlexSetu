"""Actual pinned RSA verification and local incident scopes, never hosted SSO."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import socket
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from google.auth import crypt, jwt
import psycopg
import pytest

from flexsetu.authorization import provision_principal, revoke_principal
from flexsetu.enterprise_identity import (PinnedOidcVerifier, bind_subject,
                                         resolve_identity, revoke_binding)
from flexsetu.errors import Conflict


@pytest.fixture(scope="module")
def identity_material():
    """Only ephemeral generated keys and synthetic identities, with no file IO."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key().public_bytes(serialization.Encoding.PEM,
                                              serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    secret = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption())
    signer = crypt.RSASigner.from_string(secret, key_id="synthetic-key")
    verifier = PinnedOidcVerifier("https://synthetic.flexsetu.invalid", "flexsetu-offline-agent",
                                  {"synthetic-key": public})
    def payload(**updates):
        now = int(time.time())
        return {"iss": verifier.issuer, "aud": verifier.audience, "sub": "synthetic-manager",
                "iat": now-60, "exp": now+300, **updates}
    def sign(**updates):
        return jwt.encode(signer, payload(**updates)).decode()
    def sign_raw(header, body):
        def enc(value):
            return base64.urlsafe_b64encode(value.encode()).rstrip(b"=")
        message = enc(header)+b"."+enc(body)
        signature = private.sign(message, padding.PKCS1v15(), hashes.SHA256())
        return (message+b"."+base64.urlsafe_b64encode(signature).rstrip(b"=")).decode()
    return verifier, public, payload, sign, sign_raw


def test_actual_pinned_signature_without_network_or_email_authority(identity_material, monkeypatch):
    verifier, _, _, sign, _ = identity_material
    monkeypatch.setattr(socket, "socket", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("network forbidden")))
    token = sign(email="untrusted@example.invalid", role="customer")
    identity = verifier.verify(token)
    assert identity.issuer == verifier.issuer and identity.subject == "synthetic-manager"
    assert identity.audience == verifier.audience and identity.expires_at > identity.issued_at
    assert "synthetic-manager" not in repr(identity) and token not in repr(identity)


@pytest.mark.parametrize("updates", [
    {"iss":"https://other.flexsetu.invalid"}, {"aud":"other-app"}, {"aud":["flexsetu-offline-agent"]},
    {"sub":""}, {"sub":123}, {"sub":"with space"}, {"sub":"a"*256}, {"sub":"ગુજરાતી"},
    {"iat":True}, {"iat":1.2}, {"exp":False}, {"exp":"123"}, {"iat":-1},
    {"iat":int(time.time())+120}, {"exp":int(time.time())-1},
    {"exp":int(time.time())+5000}, {"nbf":int(time.time())+120}, {"nbf":True},
])
def test_bad_signed_claims_fail_closed(identity_material, updates):
    verifier, _, _, sign, _ = identity_material
    with pytest.raises(Conflict, match="Identity or incident access"):
        verifier.verify(sign(**updates))


def test_strict_expiry_and_old_identity_boundaries(identity_material, monkeypatch):
    from flexsetu import enterprise_identity
    verifier, public, _, sign, _ = identity_material
    now = int(time.time())
    monkeypatch.setattr(enterprise_identity, "_now_seconds", lambda: now)
    with pytest.raises(Conflict):
        verifier.verify(sign(iat=now-60, exp=now))
    short = PinnedOidcVerifier(verifier.issuer, verifier.audience, {"synthetic-key":public}, max_age_seconds=60)
    with pytest.raises(Conflict):
        short.verify(sign(iat=now-61, exp=now+1))
    assert short.verify(sign(iat=now-59, exp=now+1)).expires_at==now+1


def test_forged_signature_unknown_key_and_algorithm_are_rejected(identity_material):
    verifier, _, payload, sign, sign_raw = identity_material
    good = sign()
    header, body, signature = good.split(".")
    bad_signature = ("A" if signature[0]!="A" else "B")+signature[1:]
    for token in (header+"."+body+"."+bad_signature,
                  sign_raw('{"alg":"RS256","kid":"unknown"}', json.dumps(payload())),
                  sign_raw('{"alg":"HS256","kid":"synthetic-key"}', json.dumps(payload())),
                  sign_raw('{"alg":"RS256","kid":"synthetic-key","jku":"https://attacker.invalid/keys"}', json.dumps(payload()))):
        with pytest.raises(Conflict):
            verifier.verify(token)


@pytest.mark.parametrize("raw_kind", ["duplicate_header", "duplicate_claim", "nonfinite", "overflow", "deep", "nondict"])
def test_strict_json_claim_envelope(identity_material, raw_kind):
    verifier, _, payload, _, sign_raw = identity_material
    header = '{"alg":"RS256","kid":"synthetic-key"}'
    body = json.dumps(payload())
    if raw_kind=="duplicate_header":
        header = '{"alg":"HS256","alg":"RS256","kid":"synthetic-key"}'
    elif raw_kind=="duplicate_claim":
        body = body[:-1]+',"aud":"flexsetu-offline-agent"}'
    elif raw_kind=="nonfinite":
        body = body[:-1]+',"ignored":NaN}'
    elif raw_kind=="overflow":
        body = body[:-1]+',"ignored":[1e400]}'
    elif raw_kind=="deep":
        body = '['*1500+'0'+']'*1500
    else:
        body = '[]'
    with pytest.raises(Conflict):
        verifier.verify(sign_raw(header, body))


@pytest.mark.parametrize("token", [None, 1, "", "a.b", "a.b.c.d", "not-an-id-token",
                                   "é.a.b", "a.b.=" , "a"*17000])
def test_non_identity_tokens_never_decode(identity_material, token):
    with pytest.raises(Conflict):
        identity_material[0].verify(token)


@pytest.mark.parametrize("issuer", ["http://synthetic.flexsetu.invalid", "https://localhost", "https://127.0.0.1",
                                    "https://[::1]", "https://user:pass@example.invalid", "https://example.invalid?issuer=x",
                                    "https://@example.invalid", "https://example.invalid/\npath",
                                    "https://example.invalid/ two", "https://example.invalid:"])
def test_issuer_configuration_has_no_local_or_url_indirection(identity_material, issuer):
    with pytest.raises(ValueError):
        PinnedOidcVerifier(issuer,"aud",{"synthetic-key":identity_material[1]})


def test_keys_are_immutable_public_configuration(identity_material):
    verifier, public, _, sign, _ = identity_material
    certs = {"synthetic-key":public}
    copy = PinnedOidcVerifier(verifier.issuer,verifier.audience,certs)
    certs.clear()
    assert copy.verify(sign()).subject=="synthetic-manager"
    with pytest.raises(ValueError):
        PinnedOidcVerifier(verifier.issuer,verifier.audience,{"synthetic-key":"not a key"})
    with pytest.raises(ValueError):
        PinnedOidcVerifier(verifier.issuer,verifier.audience,{"synthetic-key":public},max_age_seconds=True)
    with pytest.raises(ValueError):
        PinnedOidcVerifier(verifier.issuer,verifier.audience,{"synthetic-key":public},max_age_seconds=3601)


@pytest.fixture
def bound_identity(seeded_db, identity_material):
    provision_principal(seeded_db,"enterprise-manager","manager")
    verifier, _, _, sign, _ = identity_material
    binding = bind_subject(seeded_db,verifier.issuer,"synthetic-manager",verifier.audience,
                           "enterprise-manager",["INC-SHORTAGE-001"])
    return seeded_db, verifier, sign, binding


@pytest.mark.postgres
def test_signed_subject_maps_to_current_role_and_explicit_incident(bound_identity):
    db,verifier,sign,binding = bound_identity
    # Signed but untrusted role/email claims cannot override the stored principal.
    token = sign(role="customer",email="synthetic-other@example.invalid")
    with db.connect() as conn,conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        result = resolve_identity(conn,token,verifier,"INC-SHORTAGE-001")
        assert result=={"principal_id":"enterprise-manager","role":"manager","binding_id":binding}
        assert set(result)=={"principal_id","role","binding_id"}
        with pytest.raises(Conflict):
            resolve_identity(conn,token,verifier,"OTHER-INCIDENT")
        with pytest.raises(Conflict):
            resolve_identity(conn,sign(sub="unbound-user"),verifier,"INC-SHORTAGE-001")


@pytest.mark.postgres
@pytest.mark.parametrize("revoke", ["binding", "principal"])
def test_revocation_is_checked_on_every_new_read(bound_identity, revoke):
    db,verifier,sign,binding = bound_identity
    token = sign()
    with db.connect() as conn:
        assert resolve_identity(conn,token,verifier,"INC-SHORTAGE-001")["role"]=="manager"
    if revoke=="binding":
        assert revoke_binding(db,binding)=={"binding_id":binding,"active":False}
        assert revoke_binding(db,binding)=={"binding_id":binding,"active":False}
    else:
        revoke_principal(db,"enterprise-manager")
    with db.connect() as conn,pytest.raises(Conflict):
        resolve_identity(conn,token,verifier,"INC-SHORTAGE-001")


@pytest.mark.postgres
@pytest.mark.parametrize("role", ["customer", "worker"])
def test_customer_and_worker_cannot_be_manager_agent_identities(seeded_db, identity_material, role):
    provision_principal(seeded_db,"wrong-role",role,"CUSTOMER-A" if role=="customer" else None)
    verifier = identity_material[0]
    with pytest.raises(Conflict):
        bind_subject(seeded_db,verifier.issuer,"subject",verifier.audience,"wrong-role",["INC-SHORTAGE-001"])


@pytest.mark.postgres
def test_binding_requires_existing_nonempty_distinct_bounded_scope(seeded_db, identity_material):
    verifier=identity_material[0]
    provision_principal(seeded_db,"planner","planner")
    for incidents in ([],["INC-SHORTAGE-001"]*2,["x"]*11,[{}]):
        with pytest.raises(ValueError):
            bind_subject(seeded_db,verifier.issuer,"subject",verifier.audience,"planner",incidents)
    with pytest.raises(Conflict):
        bind_subject(seeded_db,verifier.issuer,"subject",verifier.audience,"planner",["MISSING"])
    with seeded_db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM enterprise_subject_bindings").fetchone()["n"]==0


@pytest.mark.postgres
def test_binding_metadata_and_revocation_are_audited_without_raw_subject(bound_identity):
    db,verifier,sign,binding=bound_identity
    token=sign()
    revoke_binding(db,binding)
    with db.connect() as conn:
        rows=conn.execute("SELECT * FROM audit_events WHERE subject_type='enterprise_binding' ORDER BY id").fetchall()
        assert [r["event_type"] for r in rows]==["ENTERPRISE_SUBJECT_BOUND","ENTERPRISE_BINDING_REVOKED"]
        text=json.dumps(rows,default=str)
        assert "synthetic-manager" not in text and token not in text
        assert conn.execute("SELECT subject_hash FROM enterprise_subject_bindings").fetchone()["subject_hash"]!="synthetic-manager"
        assert conn.execute("SELECT COUNT(*) AS n FROM consents").fetchone()["n"]==0
        assert conn.execute("SELECT COUNT(*) AS n FROM reservations").fetchone()["n"]==0


@pytest.mark.postgres
def test_binding_identity_and_scope_are_immutable_and_cannot_reactivate(bound_identity):
    db,_,_,binding=bound_identity
    with db.connect() as conn,pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE enterprise_subject_bindings SET subject_hash=%s WHERE id=%s",("0"*64,binding))
    with db.connect() as conn,pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("DELETE FROM enterprise_binding_incidents WHERE binding_id=%s",(binding,))
    revoke_binding(db,binding)
    with db.connect() as conn,pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE enterprise_subject_bindings SET active=true WHERE id=%s",(binding,))


@pytest.mark.postgres
def test_duplicate_binding_cannot_silently_replace_principal(bound_identity):
    db,verifier,_,_=bound_identity
    provision_principal(db,"another-manager","manager")
    with pytest.raises(Conflict):
        bind_subject(db,verifier.issuer,"synthetic-manager",verifier.audience,
                     "another-manager",["INC-SHORTAGE-001"])


@pytest.mark.postgres
def test_concurrent_revocation_has_an_observable_effect_on_next_transaction(bound_identity):
    db,verifier,sign,binding=bound_identity
    token=sign()
    with db.connect() as snapshot,snapshot.transaction():
        snapshot.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        assert resolve_identity(snapshot,token,verifier,"INC-SHORTAGE-001")["binding_id"]==binding
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(revoke_binding,db,binding).result(timeout=5)
        # Snapshot isolation is intentional; the tool must recheck in a fresh
        # transaction after expensive work, rather than trust this old snapshot.
        assert resolve_identity(snapshot,token,verifier,"INC-SHORTAGE-001")["binding_id"]==binding
    with db.connect() as fresh,pytest.raises(Conflict):
        resolve_identity(fresh,token,verifier,"INC-SHORTAGE-001")


@pytest.mark.postgres
def test_cannot_expand_an_existing_binding_with_a_new_incident(bound_identity):
    db, verifier, sign, binding = bound_identity
    with db.connect() as conn:
        conn.execute("""INSERT INTO incidents(id,kind,detected_at)
                        VALUES ('OTHER-INCIDENT','SHORTAGE',clock_timestamp())""")
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("INSERT INTO enterprise_binding_incidents VALUES (%s, %s)",
                         (binding, "OTHER-INCIDENT"))
        with pytest.raises(Conflict):
            resolve_identity(conn, sign(), verifier, "OTHER-INCIDENT")
        assert resolve_identity(conn, sign(), verifier, "INC-SHORTAGE-001")["binding_id"] == binding


@pytest.mark.postgres
def test_second_audit_grant_cannot_rewrite_binding_scope(bound_identity):
    db, _, _, binding = bound_identity
    with db.connect() as conn, pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("""INSERT INTO audit_events(actor,event_type,subject_type,subject_id,payload)
            VALUES ('local-administrator','ENTERPRISE_SUBJECT_BOUND','enterprise_binding',%s,
                    '{"incident_ids":["OTHER-INCIDENT"]}')""", (binding,))


@pytest.mark.postgres
def test_uncommitted_scope_is_not_authority_before_deferred_check(bound_identity):
    db, verifier, sign, binding = bound_identity
    with db.connect() as conn, pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("""INSERT INTO incidents(id,kind,detected_at)
                        VALUES ('OTHER-INCIDENT','SHORTAGE',clock_timestamp())""")
        conn.execute("INSERT INTO enterprise_binding_incidents VALUES (%s, %s)",
                     (binding, "OTHER-INCIDENT"))
        with pytest.raises(Conflict):
            resolve_identity(conn, sign(), verifier, "OTHER-INCIDENT")


@pytest.mark.postgres
@pytest.mark.parametrize("extra_incident", [False, True])
def test_upgrading_005_checks_original_scope(request, monkeypatch, tmp_path, extra_incident):
    from flexsetu import database
    from fastapi.testclient import TestClient
    from flexsetu.main import create_app

    # Build a real 005 schema and grant before applying the next migration.
    previous = tmp_path / "migrations"
    previous.mkdir()
    for file in database.files("flexsetu").joinpath("migrations").iterdir():
        if file.name.endswith(".sql") and file.name[:3] <= "005":
            (previous / file.name).write_bytes(file.read_bytes())
    with monkeypatch.context() as patch:
        patch.setattr(database, "files", lambda _: tmp_path)
        db, verifier, sign, binding = request.getfixturevalue("bound_identity")
    with TestClient(create_app(db)) as client:
        assert client.get("/readyz").status_code == 503
        if extra_incident:
            with db.connect() as conn:
                conn.execute("""INSERT INTO incidents(id,kind,detected_at)
                                VALUES ('OTHER-INCIDENT','SHORTAGE',clock_timestamp())""")
                conn.execute("INSERT INTO enterprise_binding_incidents VALUES (%s,%s)",
                             (binding, "OTHER-INCIDENT"))
            with pytest.raises(psycopg.errors.CheckViolation):
                db.migrate()
            assert client.get("/readyz").status_code == 503
            with db.connect() as conn:
                assert conn.execute("SELECT count(*) AS n FROM enterprise_binding_incidents").fetchone()["n"] == 2
        else:
            assert db.migrate() == ["006_enterprise_scope.sql"]
            assert db.migrate() == []
            assert client.get("/readyz").status_code == 200
            with db.connect() as conn:
                assert resolve_identity(conn, sign(), verifier, "INC-SHORTAGE-001")["binding_id"] == binding
