-- Migration 005 already made scope rows and audit records append-only. A
-- binding must also never gain a new incident outside its original grant.
LOCK TABLE enterprise_binding_incidents IN SHARE ROW EXCLUSIVE MODE;
CREATE UNIQUE INDEX enterprise_one_grant_per_binding ON audit_events(subject_id)
    WHERE subject_type='enterprise_binding' AND event_type='ENTERPRISE_SUBJECT_BOUND';

CREATE FUNCTION enterprise_incident_granted(text, text) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM audit_events
        WHERE subject_type='enterprise_binding' AND event_type='ENTERPRISE_SUBJECT_BOUND'
          AND subject_id=$1 AND payload->'incident_ids' @> jsonb_build_array($2)
    );
$$;

-- Abort upgrades on undocumented access. Never silently bless or delete it.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM enterprise_binding_incidents
               WHERE NOT enterprise_incident_granted(binding_id, incident_id)) THEN
        RAISE EXCEPTION 'incident scope outside original grant' USING ERRCODE='23514';
    END IF;
END;
$$;

CREATE FUNCTION check_enterprise_incident_grant() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT enterprise_incident_granted(NEW.binding_id, NEW.incident_id) THEN
        RAISE EXCEPTION 'incident scope outside original grant' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;

-- bind_subject writes all scope rows and then the grant in one transaction.
CREATE CONSTRAINT TRIGGER enterprise_scope_granted AFTER INSERT ON enterprise_binding_incidents
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION check_enterprise_incident_grant();
