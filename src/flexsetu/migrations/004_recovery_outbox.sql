-- Transactional local outbox. This is not a distributed transaction with an ERP.
CREATE TABLE workflow_outbox (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    plan_hash text NOT NULL UNIQUE REFERENCES workflow_plans(plan_hash),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object' AND octet_length(payload::text) <= 262144),
    state text NOT NULL DEFAULT 'PENDING' CHECK (state IN
        ('PENDING','SENDING','RETRY','DELIVERED','RECONCILE_REQUIRED','FAILED')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    next_attempt_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    lease_until timestamptz,
    claim_token text,
    last_error text CHECK (last_error IS NULL OR last_error ~ '^[A-Z_]{1,64}$'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK ((lease_until IS NULL) = (claim_token IS NULL)),
    CHECK (state <> 'SENDING' OR (lease_until IS NOT NULL AND attempts > 0))
);
CREATE INDEX workflow_outbox_dispatch_idx ON workflow_outbox(state,next_attempt_at,created_at);

CREATE FUNCTION protect_outbox_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'immutable outbox identity' USING ERRCODE = '23514';
    END IF;
    IF NEW.id IS DISTINCT FROM OLD.id OR NEW.plan_hash IS DISTINCT FROM OLD.plan_hash
       OR NEW.payload IS DISTINCT FROM OLD.payload OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'immutable outbox identity' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER workflow_outbox_identity BEFORE UPDATE OR DELETE ON workflow_outbox
    FOR EACH ROW EXECUTE FUNCTION protect_outbox_identity();

CREATE TABLE workflow_outbox_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id text NOT NULL REFERENCES workflow_outbox(id),
    actor text NOT NULL,
    action text NOT NULL CHECK (action ~ '^[A-Z_]{1,64}$'),
    previous_state text NOT NULL,
    new_state text NOT NULL,
    attempt integer NOT NULL CHECK (attempt BETWEEN 0 AND 3),
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX workflow_outbox_events_event_idx ON workflow_outbox_events(event_id,id);
CREATE TRIGGER workflow_outbox_events_immutable BEFORE UPDATE OR DELETE ON workflow_outbox_events
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();

-- Explicitly synthetic external-side inbox; its own connection commits separately.
-- Acceptance here means the simulated ERP recorded a command, not goods delivered.
CREATE TABLE simulated_erp_inbox (
    event_id text PRIMARY KEY CHECK (event_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object' AND octet_length(payload::text) <= 262144),
    received_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER simulated_erp_inbox_immutable BEFORE UPDATE OR DELETE ON simulated_erp_inbox
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
