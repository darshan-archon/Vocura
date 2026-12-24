-- VOCURA 2.0+S control push (reception/control_stream.py, docs/v2s/M7-DESIGN.md): that something about who controls a call
-- changed, never what. Written only for calls that a voice worker follows, so nothing with V2S_CONTROL_PUSH=0.
-- Runs after registry.sql, which adds calls.registry_mode. No foreign key: this table must never block or fail a call.
CREATE TABLE IF NOT EXISTS control_outbox (
  call_id uuid NOT NULL, xid xid8 NOT NULL DEFAULT pg_current_xact_id(), seq bigint GENERATED ALWAYS AS IDENTITY,
  source text NOT NULL, owner boolean NOT NULL DEFAULT false, lease uuid,
  started bigint, -- when that worker's job began, in milliseconds by its own clock
  at timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY (call_id, xid)
);
ALTER TABLE control_outbox ADD COLUMN IF NOT EXISTS seen timestamptz; -- when that worker last acknowledged something
ALTER TABLE control_outbox ADD COLUMN IF NOT EXISTS heard integer NOT NULL DEFAULT 0; -- how often that was written down
CREATE INDEX IF NOT EXISTS control_outbox_age ON control_outbox(at);
CREATE OR REPLACE FUNCTION publish_control_change() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  changed uuid;
  new_owner boolean := false;
BEGIN
  IF TG_TABLE_NAME = 'calls' THEN
    changed := NEW.id;
    new_owner := OLD.paused AND NOT NEW.paused;
  ELSIF TG_OP = 'DELETE' THEN
    changed := OLD.call_id;
  ELSE
    changed := NEW.call_id;
    IF TG_TABLE_NAME = 'handoffs' AND TG_OP = 'UPDATE' THEN
      new_owner := OLD.joined_at IS NULL AND NEW.joined_at IS NOT NULL;
    END IF;
  END IF;
  IF EXISTS (SELECT 1 FROM control_outbox o WHERE o.call_id = changed) THEN
    INSERT INTO control_outbox AS o (call_id, source, owner) VALUES (changed, TG_TABLE_NAME, coalesce(new_owner, false))
      ON CONFLICT (call_id, xid) DO UPDATE SET owner = o.owner OR excluded.owner;
    PERFORM pg_notify('vocura_control', '');
  END IF;
  RETURN NULL;
END $$;
CREATE OR REPLACE TRIGGER control_changed AFTER INSERT OR UPDATE OR DELETE ON handoffs
FOR EACH ROW EXECUTE FUNCTION publish_control_change();
CREATE OR REPLACE TRIGGER control_changed AFTER UPDATE OF closed_at, paused, language, registry_mode ON calls
FOR EACH ROW WHEN ((OLD.closed_at, OLD.paused, OLD.language, OLD.registry_mode)
  IS DISTINCT FROM (NEW.closed_at, NEW.paused, NEW.language, NEW.registry_mode)) EXECUTE FUNCTION publish_control_change();
CREATE OR REPLACE TRIGGER control_changed AFTER INSERT ON turns
FOR EACH ROW EXECUTE FUNCTION publish_control_change();
CREATE OR REPLACE TRIGGER control_changed AFTER INSERT OR DELETE ON pending_screens
FOR EACH ROW EXECUTE FUNCTION publish_control_change();
