"""Pinned, local OIDC identity preparation; no hosted Enterprise authentication.

No discovery, certificate fetch, ADC or inference occurs here. A trusted operator
pins issuer/audience and signing keys. Real Enterprise ingress identity transport
still needs separate verification: an email or an OAuth access token is not an
identity proof accepted by this boundary.
"""
from __future__ import annotations

import base64
from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
import ipaddress
import json
import math
import re
import secrets
import time
from types import MappingProxyType
from urllib.parse import urlsplit

import psycopg
from psycopg.types.json import Jsonb
from pydantic import TypeAdapter

from flexsetu.database import Database
from flexsetu.errors import Conflict
from flexsetu.importing import _no_duplicate_keys
from flexsetu.schemas import Identifier

_ID = TypeAdapter(Identifier)
_REJECTED = "Identity or incident access is not authorized."


def _issuer(value: str) -> str:
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
        if (not isinstance(value, str) or not 1 <= len(value) <= 200
                or parts.scheme != "https" or not hostname
                or parts.netloc not in (hostname, hostname + ":443")
                or any(not 33 <= ord(c) <= 126 for c in value)
                or parts.query or parts.fragment or "?" in value or "#" in value
                or "\\" in value
                or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", hostname)
                or hostname == "localhost" or hostname.endswith(".localhost")
                or parts.port not in (None, 443) or any(x in parts.path for x in ("..", "//", "%"))):
            raise ValueError
        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            pass
        else:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Configure a bounded HTTPS identity issuer, without local hosts or URL indirection.") from None
    return value


def _opaque(value: str, label: str, maximum: int = 255) -> str:
    if (not isinstance(value, str) or not 1 <= len(value) <= maximum
            or not value.isascii() or any(not 33 <= ord(c) <= 126 for c in value)):
        raise ValueError("Invalid bounded identity " + label + ".")
    return value


def _now_seconds() -> int:
    return int(time.time())


def _json_segment(segment: str) -> dict:
    if len(segment)>12000:
        raise ValueError
    raw = base64.b64decode(segment + "=" * (-len(segment) % 4), altchars=b"-_", validate=True)
    def reject_constant(value):
        raise ValueError
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError
        return number
    result = json.loads(raw, object_pairs_hook=_no_duplicate_keys, parse_constant=reject_constant,
                        parse_float=finite_float)
    if not isinstance(result, dict) or len(result)>32:
        raise ValueError
    return result


@dataclass(frozen=True, slots=True)
class VerifiedIdentity:
    """Internal verified result, never accepted as a caller-supplied credential."""
    issuer: str
    subject: str = field(repr=False)
    audience: str
    issued_at: int
    expires_at: int


@dataclass(frozen=True, slots=True, init=False)
class PinnedOidcVerifier:
    issuer: str
    audience: str
    max_age_seconds: int
    _certificates: Mapping[str, str] = field(repr=False)

    def __init__(self, issuer: str, audience: str, certificates: Mapping[str, str],
                 max_age_seconds: int = 3600):
        issuer = _issuer(issuer)
        audience = _opaque(audience, "audience")
        if (type(max_age_seconds) is not int or not 1 <= max_age_seconds <= 3600
                or not isinstance(certificates, Mapping) or not 1 <= len(certificates) <= 8):
            raise ValueError("Invalid bounded pinned identity configuration.")
        # Optional SDK dependencies are loaded only when explicitly constructing
        # this verifier, never for ordinary offline configuration or app startup.
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            from google.auth import jwt as _jwt  # Verify optional SDK availability without a client.
        except ImportError:
            raise RuntimeError("Pinned identity verification requires the optional live dependencies.") from None
        public_keys = {}
        for kid, pem in certificates.items():
            if (not isinstance(kid, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", kid) is None
                    or not isinstance(pem, str) or not pem.isascii() or not 1 <= len(pem) <= 16384):
                raise ValueError("Invalid pinned signing key configuration.")
            try:
                if pem.startswith("-----BEGIN CERTIFICATE-----"):
                    key = x509.load_pem_x509_certificate(pem.encode("ascii")).public_key()
                elif pem.startswith("-----BEGIN PUBLIC KEY-----") or pem.startswith("-----BEGIN RSA PUBLIC KEY-----"):
                    key = serialization.load_pem_public_key(pem.encode("ascii"))
                else:
                    raise ValueError
                if not isinstance(key, rsa.RSAPublicKey) or not 2048 <= key.key_size <= 4096:
                    raise ValueError
            except (ValueError, TypeError):
                raise ValueError("Pinned signing keys must be public RSA keys of 2048–4096 bits.") from None
            public_keys[kid] = pem
        object.__setattr__(self, "issuer", issuer)
        object.__setattr__(self, "audience", audience)
        object.__setattr__(self, "max_age_seconds", max_age_seconds)
        object.__setattr__(self, "_certificates", MappingProxyType(public_keys))

    def verify(self, token: str) -> VerifiedIdentity:
        """Verify signature and exact claims, with strict expiry and no URL fetch."""
        try:
            if (not isinstance(token, str) or not token.isascii() or not 1 <= len(token) <= 16384
                    or re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token) is None):
                raise ValueError
            header, payload, _ = token.split(".")
            header, payload = _json_segment(header), _json_segment(payload)
            if (set(header)-{"alg", "kid", "typ"} or header.get("alg")!="RS256"
                    or header.get("kid") not in self._certificates
                    or header.get("typ", "JWT")!="JWT"):
                raise ValueError
            if payload.get("iss")!=self.issuer or payload.get("aud")!=self.audience:
                raise ValueError
            subject = _opaque(payload.get("sub"), "subject")
            issued, expiry = payload.get("iat"), payload.get("exp")
            if type(issued) is not int or type(expiry) is not int:
                raise ValueError
            now = _now_seconds()
            if not 0 <= issued <= now < expiry or expiry-issued>self.max_age_seconds or now-issued>self.max_age_seconds:
                raise ValueError
            if "nbf" in payload and (type(payload["nbf"]) is not int or not 0 <= payload["nbf"] <= now < expiry):
                raise ValueError
            from google.auth import jwt
            verified = jwt.decode(token, certs=self._certificates, audience=self.audience,
                                  clock_skew_in_seconds=0)
            if verified!=payload or _now_seconds()>=expiry:
                raise ValueError
            return VerifiedIdentity(self.issuer, subject, self.audience, issued, expiry)
        except (ValueError, TypeError, KeyError, RecursionError, UnicodeError, OverflowError):
            raise Conflict(_REJECTED) from None


def bind_subject(db: Database, issuer: str, subject: str, audience: str,
                 principal_id: str, incident_ids) -> str:
    """Trusted local administration only; no identity created from model text."""
    issuer, subject, audience = _issuer(issuer), _opaque(subject, "subject"), _opaque(audience, "audience")
    principal_id = _ID.validate_python(principal_id)
    if not isinstance(incident_ids, (list, tuple)) or not 1 <= len(incident_ids) <= 10:
        raise ValueError("Bind one to ten distinct explicit incident identifiers.")
    incident_ids = sorted(_ID.validate_python(value) for value in incident_ids)
    if len(set(incident_ids))!=len(incident_ids):
        raise ValueError("Bind one to ten distinct explicit incident identifiers.")
    binding_id = "binding-" + secrets.token_hex(16)
    try:
        with db.connect() as conn, conn.transaction():
            principal = conn.execute("SELECT role,active FROM local_principals WHERE id=%s FOR SHARE",
                                     (principal_id,)).fetchone()
            if principal is None or not principal["active"] or principal["role"] not in {"planner", "manager"}:
                raise Conflict(_REJECTED)
            conn.execute("""INSERT INTO enterprise_subject_bindings
                (id,issuer,audience,subject_hash,principal_id) VALUES (%s,%s,%s,%s,%s)""",
                (binding_id, issuer, audience, sha256(subject.encode("ascii")).hexdigest(), principal_id))
            for incident_id in incident_ids:
                conn.execute("INSERT INTO enterprise_binding_incidents(binding_id,incident_id) VALUES (%s,%s)",
                             (binding_id, incident_id))
            conn.execute("""INSERT INTO audit_events(actor,event_type,subject_type,subject_id,payload)
                VALUES ('local-administrator','ENTERPRISE_SUBJECT_BOUND','enterprise_binding',%s,%s)""",
                (binding_id, Jsonb({"principal_id": principal_id, "incident_ids": incident_ids,
                                    "identity_source": "locally_pinned_oidc_preparation"})))
    except psycopg.IntegrityError:
        raise Conflict("Identity binding already exists or incident scope is invalid.") from None
    return binding_id


def revoke_binding(db: Database, binding_id: str) -> dict:
    binding_id = _ID.validate_python(binding_id)
    with db.connect() as conn, conn.transaction():
        binding = conn.execute("SELECT active FROM enterprise_subject_bindings WHERE id=%s FOR UPDATE",
                               (binding_id,)).fetchone()
        if binding is None:
            raise Conflict(_REJECTED)
        if binding["active"]:
            conn.execute("UPDATE enterprise_subject_bindings SET active=false WHERE id=%s", (binding_id,))
            conn.execute("""INSERT INTO audit_events(actor,event_type,subject_type,subject_id,payload)
                VALUES ('local-administrator','ENTERPRISE_BINDING_REVOKED','enterprise_binding',%s,'{}'::jsonb)""",
                (binding_id,))
    return {"binding_id": binding_id, "active": False}


def resolve_identity(conn, token: str, verifier: PinnedOidcVerifier, incident_id: str) -> dict:
    """Authenticate anew and scope each tool read; accepts no decoded assertion."""
    if not isinstance(verifier, PinnedOidcVerifier):
        raise Conflict(_REJECTED)
    incident_id = _ID.validate_python(incident_id)
    identity = verifier.verify(token)
    row = conn.execute("""SELECT b.id AS binding_id,p.id AS principal_id,p.role
        FROM enterprise_subject_bindings b JOIN local_principals p ON p.id=b.principal_id
        JOIN enterprise_binding_incidents i ON i.binding_id=b.id
        WHERE b.issuer=%s AND b.audience=%s AND b.subject_hash=%s AND b.active AND p.active
          AND p.role IN ('planner','manager') AND i.incident_id=%s
          AND enterprise_incident_granted(b.id, i.incident_id)""",
        (identity.issuer, identity.audience, sha256(identity.subject.encode("ascii")).hexdigest(), incident_id)).fetchone()
    if row is None or _now_seconds()>=identity.expires_at:
        raise Conflict(_REJECTED)
    return row
