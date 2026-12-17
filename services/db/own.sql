-- Hands every object in the public schema of the current database to :role (tables, views, sequences that no
-- table owns, functions). Objects made by older versions as the superuser are the ones that move.
SELECT set_config('setup.role', :'role', false) \g /dev/null
SELECT format('ALTER SCHEMA public OWNER TO %I', :'role') \gexec
DO $$
DECLARE
  target text := current_setting('setup.role');
  item record;
BEGIN
  FOR item IN
    SELECT format('ALTER %s %I.%I OWNER TO %I',
                  CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' WHEN 'S' THEN 'SEQUENCE' ELSE 'TABLE' END,
                  n.nspname, c.relname, target) AS command
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
       AND pg_get_userbyid(c.relowner) <> target
       -- a sequence that belongs to a table column moves with its table
       AND NOT (c.relkind = 'S' AND EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('a', 'i')))
     ORDER BY c.relkind = 'S', c.relkind IN ('v', 'm')
  LOOP
    EXECUTE item.command;
  END LOOP;
  FOR item IN
    SELECT format('ALTER FUNCTION %s OWNER TO %I', p.oid::regprocedure, target) AS command
      FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'public' AND pg_get_userbyid(p.proowner) <> target
  LOOP
    EXECUTE item.command;
  END LOOP;
END $$;
SELECT format('GRANT CONNECT, TEMPORARY ON DATABASE %I TO %I', current_database(), :'role') \gexec
