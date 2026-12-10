-- Immutable proposals and approvals; mutable state is a projection of audit history.
CREATE TABLE workflow_plans (
    plan_hash text PRIMARY KEY CHECK (plan_hash ~ '^[0-9a-f]{64}$'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'),
    basis_hash text NOT NULL CHECK (basis_hash ~ '^[0-9a-f]{64}$'),
    snapshot_request jsonb NOT NULL CHECK (jsonb_typeof(snapshot_request)='object'),
    proposer text NOT NULL REFERENCES local_principals(id),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL CHECK (expires_at>created_at)
);
CREATE TABLE workflow_order_bases (
    plan_hash text NOT NULL REFERENCES workflow_plans(plan_hash),
    order_id text NOT NULL,
    base_revision integer NOT NULL CHECK (base_revision>0),
    PRIMARY KEY(plan_hash,order_id),
    FOREIGN KEY(order_id,base_revision) REFERENCES order_revisions(order_id,version)
);
CREATE TABLE workflow_approvals (
    id text PRIMARY KEY,
    plan_hash text NOT NULL REFERENCES workflow_plans(plan_hash),
    manager text NOT NULL REFERENCES local_principals(id),
    consents jsonb NOT NULL CHECK (jsonb_typeof(consents)='object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL CHECK (expires_at>created_at)
);
ALTER TABLE consent_challenges ADD CONSTRAINT challenge_plan_fk
    FOREIGN KEY(plan_hash) REFERENCES workflow_plans(plan_hash);
ALTER TABLE consent_metadata ADD CONSTRAINT consent_plan_fk
    FOREIGN KEY(plan_hash) REFERENCES workflow_plans(plan_hash);
CREATE TABLE workflow_runs (
    plan_hash text PRIMARY KEY REFERENCES workflow_plans(plan_hash),
    state text NOT NULL CHECK (state IN ('PROPOSED','AWAITING_APPROVAL','APPROVED','COMMITTED',
        'MONITORING','CLOSED','RECONCILE_REQUIRED','ESCALATED','STALE')),
    approval_id text REFERENCES workflow_approvals(id),
    version integer NOT NULL DEFAULT 1 CHECK (version>0),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE workflow_requests (
    idempotency_key text PRIMARY KEY,
    principal text NOT NULL REFERENCES local_principals(id),
    kind text NOT NULL CHECK (kind IN ('APPROVE','COMMIT')),
    payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
    result jsonb NOT NULL CHECK (jsonb_typeof(result)='object')
);
CREATE TABLE workflow_supply_claims (
    plan_hash text NOT NULL REFERENCES workflow_plans(plan_hash),
    supply_id text NOT NULL REFERENCES supply_events(id),
    order_id text NOT NULL REFERENCES orders(id),
    quantity integer NOT NULL CHECK (quantity>0),
    PRIMARY KEY(plan_hash,supply_id,order_id)
);
CREATE INDEX workflow_claim_supply_idx ON workflow_supply_claims(supply_id);
CREATE INDEX audit_plan_payload_idx ON audit_events((payload->>'plan_hash'),id);
CREATE TRIGGER workflow_plan_immutable BEFORE UPDATE OR DELETE ON workflow_plans
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER workflow_base_immutable BEFORE UPDATE OR DELETE ON workflow_order_bases
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER workflow_approval_immutable BEFORE UPDATE OR DELETE ON workflow_approvals
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER workflow_request_immutable BEFORE UPDATE OR DELETE ON workflow_requests
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER workflow_claim_immutable BEFORE UPDATE OR DELETE ON workflow_supply_claims
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
