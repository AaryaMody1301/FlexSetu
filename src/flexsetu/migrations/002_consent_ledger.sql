-- Phase 4 local identities and append-only, exact-plan consent evidence.
-- Credentials are high entropy random bearers: only SHA-256 hashes are stored.
CREATE TABLE local_principals (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    role text NOT NULL CHECK (role IN ('customer','planner','manager','worker')),
    customer_id text REFERENCES customers(id),
    token_hash text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK ((role='customer') = (customer_id IS NOT NULL))
);
CREATE TABLE consent_challenges (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    plan_hash text NOT NULL CHECK (plan_hash ~ '^[0-9a-f]{64}$'),
    order_id text NOT NULL,
    base_revision integer NOT NULL CHECK (base_revision > 0),
    customer_id text NOT NULL,
    principal_id text NOT NULL REFERENCES local_principals(id),
    terms jsonb NOT NULL CHECK (jsonb_typeof(terms)='object'),
    terms_hash text NOT NULL CHECK (terms_hash ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    FOREIGN KEY (order_id,base_revision) REFERENCES order_revisions(order_id,version),
    FOREIGN KEY (order_id,customer_id) REFERENCES orders(id,customer_id),
    CHECK (expires_at > created_at)
);
CREATE INDEX consent_challenges_scope_idx ON consent_challenges(order_id,plan_hash);
CREATE TABLE consent_metadata (
    consent_id text PRIMARY KEY REFERENCES consents(id),
    challenge_id text NOT NULL UNIQUE REFERENCES consent_challenges(id),
    plan_hash text NOT NULL CHECK (plan_hash ~ '^[0-9a-f]{64}$'),
    order_id text NOT NULL REFERENCES orders(id),
    principal_id text NOT NULL REFERENCES local_principals(id),
    consent_version integer NOT NULL CHECK (consent_version > 0),
    terms_hash text NOT NULL CHECK (terms_hash ~ '^[0-9a-f]{64}$'),
    UNIQUE (order_id,consent_version)
);
CREATE TABLE consent_revocations (
    consent_id text PRIMARY KEY REFERENCES consents(id),
    principal_id text NOT NULL REFERENCES local_principals(id),
    revoked_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER consents_immutable BEFORE UPDATE OR DELETE ON consents
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER consent_challenges_immutable BEFORE UPDATE OR DELETE ON consent_challenges
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER consent_metadata_immutable BEFORE UPDATE OR DELETE ON consent_metadata
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER consent_revocations_immutable BEFORE UPDATE OR DELETE ON consent_revocations
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
