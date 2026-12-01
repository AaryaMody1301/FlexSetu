-- Phase 1: synthetic, local PostgreSQL foundation. Application transactions enforce
-- aggregate reservation limits; no CHECK constraint pretends to inspect other rows.
CREATE TABLE warehouses (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200)
);
CREATE TABLE skus (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200)
);
CREATE TABLE customers (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200)
);
CREATE TABLE orders (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    customer_id text NOT NULL REFERENCES customers(id),
    sku_id text NOT NULL REFERENCES skus(id),
    warehouse_id text NOT NULL REFERENCES warehouses(id),
    quantity integer NOT NULL CONSTRAINT orders_quantity_positive CHECK (quantity > 0),
    original_due_at timestamptz NOT NULL,
    original_terms jsonb NOT NULL CHECK (jsonb_typeof(original_terms) = 'object'),
    version integer NOT NULL DEFAULT 1 CHECK (version = 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, customer_id),
    UNIQUE (id, sku_id, warehouse_id)
);
CREATE INDEX orders_customer_idx ON orders(customer_id);
CREATE INDEX orders_sku_warehouse_idx ON orders(sku_id, warehouse_id);
CREATE INDEX orders_warehouse_idx ON orders(warehouse_id);

CREATE TABLE order_revisions (
    order_id text NOT NULL REFERENCES orders(id),
    version integer NOT NULL CHECK (version > 0),
    terms jsonb NOT NULL CHECK (jsonb_typeof(terms) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (order_id, version)
);
CREATE TABLE inventory (
    sku_id text NOT NULL REFERENCES skus(id),
    warehouse_id text NOT NULL REFERENCES warehouses(id),
    on_hand integer NOT NULL CHECK (on_hand >= 0),
    reserved integer NOT NULL DEFAULT 0,
    available_to_promise integer GENERATED ALWAYS AS (on_hand - reserved) STORED,
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    observed_at timestamptz NOT NULL,
    PRIMARY KEY (sku_id, warehouse_id),
    CONSTRAINT inventory_balances CHECK (reserved >= 0 AND reserved <= on_hand)
);
CREATE INDEX inventory_warehouse_idx ON inventory(warehouse_id);
CREATE TABLE inventory_snapshots (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sku_id text NOT NULL,
    warehouse_id text NOT NULL,
    on_hand integer NOT NULL CHECK (on_hand >= 0),
    reserved integer NOT NULL,
    available_to_promise integer GENERATED ALWAYS AS (on_hand - reserved) STORED,
    version integer NOT NULL CHECK (version > 0),
    observed_at timestamptz NOT NULL,
    FOREIGN KEY (sku_id, warehouse_id) REFERENCES inventory(sku_id, warehouse_id),
    UNIQUE (sku_id, warehouse_id, version),
    CONSTRAINT snapshot_balances CHECK (reserved >= 0 AND reserved <= on_hand)
);
CREATE TABLE supply_events (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    sku_id text NOT NULL REFERENCES skus(id),
    warehouse_id text NOT NULL REFERENCES warehouses(id),
    quantity integer NOT NULL CHECK (quantity > 0),
    arrival_at timestamptz NOT NULL,
    status text NOT NULL CHECK (status IN ('PLANNED','CONFIRMED','DELAYED','CANCELLED','RECEIVED')),
    source text NOT NULL CHECK (source ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    source_event_id text NOT NULL CHECK (source_event_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    UNIQUE (source, source_event_id)
);
CREATE INDEX supply_sku_warehouse_idx ON supply_events(sku_id, warehouse_id);
CREATE INDEX supply_warehouse_idx ON supply_events(warehouse_id);
CREATE TABLE incidents (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    kind text NOT NULL CHECK (kind IN ('SHORTAGE','SUPPLY_DELAY')),
    status text NOT NULL DEFAULT 'DETECTED' CHECK (status = 'DETECTED'),
    source_event_id text REFERENCES supply_events(id),
    detected_at timestamptz NOT NULL
);
CREATE INDEX incidents_source_idx ON incidents(source_event_id);
CREATE TABLE incident_orders (
    incident_id text NOT NULL REFERENCES incidents(id),
    order_id text NOT NULL REFERENCES orders(id),
    PRIMARY KEY (incident_id, order_id)
);
CREATE INDEX incident_orders_order_idx ON incident_orders(order_id);

-- Storage only: no consent capture/authorization workflow exists in Phase 1.
CREATE TABLE consents (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    order_id text NOT NULL,
    order_version integer NOT NULL,
    customer_id text NOT NULL,
    terms jsonb NOT NULL CHECK (jsonb_typeof(terms) = 'object'),
    captured_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    evidence_ref text NOT NULL CHECK (length(btrim(evidence_ref)) > 0),
    state text NOT NULL CHECK (state IN ('CONFIRMED','REVOKED','EXPIRED')),
    FOREIGN KEY (order_id, order_version) REFERENCES order_revisions(order_id, version),
    FOREIGN KEY (order_id, customer_id) REFERENCES orders(id, customer_id),
    CHECK (expires_at > captured_at),
    CHECK (revoked_at IS NULL OR revoked_at >= captured_at)
);
CREATE INDEX consents_order_version_idx ON consents(order_id, order_version);
CREATE INDEX consents_order_customer_idx ON consents(order_id, customer_id);
CREATE TABLE audit_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    actor text NOT NULL CHECK (length(btrim(actor)) > 0),
    event_type text NOT NULL CHECK (length(btrim(event_type)) > 0),
    subject_type text NOT NULL CHECK (length(btrim(subject_type)) > 0),
    subject_id text NOT NULL CHECK (length(btrim(subject_id)) > 0),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object')
);
CREATE INDEX audit_subject_idx ON audit_events(subject_type, subject_id, id);
CREATE TABLE import_batches (
    dataset_id text PRIMARY KEY CHECK (dataset_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    counts jsonb NOT NULL CHECK (jsonb_typeof(counts) = 'object'),
    imported_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE reservation_requests (
    idempotency_key text PRIMARY KEY CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 128),
    payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
    result jsonb CHECK (result IS NULL OR jsonb_typeof(result) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE reservations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_key text NOT NULL REFERENCES reservation_requests(idempotency_key),
    order_id text NOT NULL,
    sku_id text NOT NULL,
    warehouse_id text NOT NULL,
    quantity integer NOT NULL CHECK (quantity > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (order_id, sku_id, warehouse_id) REFERENCES orders(id, sku_id, warehouse_id),
    FOREIGN KEY (sku_id, warehouse_id) REFERENCES inventory(sku_id, warehouse_id),
    UNIQUE (request_key, order_id)
);
CREATE INDEX reservations_order_idx ON reservations(order_id);
CREATE INDEX reservations_inventory_idx ON reservations(sku_id, warehouse_id);

-- These guards apply to ordinary DML; a database owner can still alter or bypass
-- them. Do not describe the audit as administrator-proof/tamper-proof storage.
CREATE FUNCTION reject_record_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'immutable record: %', TG_TABLE_NAME USING ERRCODE = '23514';
END;
$$;
CREATE TRIGGER orders_immutable BEFORE UPDATE OR DELETE ON orders
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER revisions_immutable BEFORE UPDATE OR DELETE ON order_revisions
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER snapshots_immutable BEFORE UPDATE OR DELETE ON inventory_snapshots
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
CREATE TRIGGER reservations_immutable BEFORE UPDATE OR DELETE ON reservations
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
