-- Local pinned-identity preparation. No hosted SSO or Enterprise connection.
CREATE TABLE enterprise_subject_bindings (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'),
    issuer text NOT NULL CHECK (length(issuer) BETWEEN 1 AND 200),
    audience text NOT NULL CHECK (length(audience) BETWEEN 1 AND 255),
    subject_hash text NOT NULL CHECK (subject_hash ~ '^[0-9a-f]{64}$'),
    principal_id text NOT NULL REFERENCES local_principals(id),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (issuer,audience,subject_hash)
);
CREATE TABLE enterprise_binding_incidents (
    binding_id text NOT NULL REFERENCES enterprise_subject_bindings(id),
    incident_id text NOT NULL REFERENCES incidents(id),
    PRIMARY KEY (binding_id,incident_id)
);
CREATE INDEX enterprise_incident_binding_idx ON enterprise_binding_incidents(incident_id);

CREATE FUNCTION protect_enterprise_binding_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' THEN
        RAISE EXCEPTION 'immutable enterprise binding identity' USING ERRCODE='23514';
    END IF;
    IF NEW.id IS DISTINCT FROM OLD.id OR NEW.issuer IS DISTINCT FROM OLD.issuer
       OR NEW.audience IS DISTINCT FROM OLD.audience OR NEW.subject_hash IS DISTINCT FROM OLD.subject_hash
       OR NEW.principal_id IS DISTINCT FROM OLD.principal_id OR NEW.created_at IS DISTINCT FROM OLD.created_at
       OR (OLD.active=false AND NEW.active=true) THEN
        RAISE EXCEPTION 'immutable enterprise binding identity' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER enterprise_binding_identity BEFORE UPDATE OR DELETE ON enterprise_subject_bindings
    FOR EACH ROW EXECUTE FUNCTION protect_enterprise_binding_identity();
CREATE TRIGGER enterprise_scope_immutable BEFORE UPDATE OR DELETE ON enterprise_binding_incidents
    FOR EACH ROW EXECUTE FUNCTION reject_record_mutation();
