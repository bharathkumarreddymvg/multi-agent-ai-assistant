-- OPTIONAL defence-in-depth (NOT applied by default).
-- RLS is bypassed by the table owner, so use a separate restricted role for the app
-- (e.g. omnimind_app) that does not own the tables, and set the user id per transaction:
--   SET LOCAL app.current_user_id = '<uuid>';
-- The application layer already enforces ownership checks on every query.
-- This file is a starting point and has NOT been tested.
CREATE ROLE omnimind_app LOGIN PASSWORD 'CHANGE_ME';
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO omnimind_app;
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['documents','document_chunks','chunk_embeddings','conversations','user_memories']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY %I ON %I USING (user_id::text = current_setting(''app.current_user_id'', true))', t||'_owner', t);
  END LOOP;
END $$;
