-- Repeatable. Applied 2026-12-10, to staging and to production.
-- The figures for the Instagram and X posts (owner's decision 2026-12-10: the posts may show what
-- is behind the paywall, the ranks of every player in a top ten, a match's predicted line-ups and
-- likely score, and the fantasy points without FPL's name, logo or prices). The posts are made by
-- a scheduled cloud run that reads the site as a signed-out visitor, and the site's sign-in asks a
-- CAPTCHA, so the export leaves what they need in one private row instead, and the run reads it
-- with a secret word.
--
--   social_docs            one row, 'social', rewritten by each export (export.store_social_doc).
--                          Shut to the public key and to signed-in callers.
--   social_doc(key)        the row's document when key is the secret word, else null. Fixed SQL,
--                          one row by primary key. The public key may call it, by POST (the word
--                          in the body, never in an address).
--   site.settings          the secret word's SHA-256, hex, in the row 'social_key'. Set in the SQL
--                          editor, never here (the repository is public), and only the hash goes
--                          there, so the word is never in the editor's history or the database's
--                          logs. Make a long random word on the Mac and hash it there:
--                            python3 -c "import secrets; print(secrets.token_urlsafe(32))"
--                            python3 -c "import getpass,hashlib; print(hashlib.sha256(getpass.getpass().encode()).hexdigest())"
--                          then, with the hex:
--                            insert into site.settings (key, value) values ('social_key', to_jsonb('<hex>'::text))
--                            on conflict (key) do update set value = excluded.value;
--                          Staging and production each get their own. With no row, social_doc
--                          answers null to everyone.
-- The word is long and random, so a plain hash is enough: there is nothing to guess.
-- The fantasy lists in the doc are FPL-derived: the second exception to "fantasy game data is
-- owner-only" (owner 2026-12-10: posting fantasy points is allowed, without FPL's name, logo or
-- prices, and the doc carries no prices).
-- Also in db/schema.sql.
BEGIN;

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;

CREATE TABLE IF NOT EXISTS public.social_docs (
    name text PRIMARY KEY CHECK (name = 'social'),
    doc jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.social_docs ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.social_doc(p_key text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    h text := (SELECT s.value #>> '{}' FROM site.settings s WHERE s.key = 'social_key');
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    IF h IS NULL OR p_key IS NULL OR pg_catalog.length(p_key) < 20
       OR pg_catalog.encode(extensions.digest(p_key, 'sha256'), 'hex') <> h THEN
        RETURN NULL;
    END IF;
    RETURN (SELECT pg_catalog.jsonb_build_object('doc', d.doc, 'updated_at', d.updated_at)
            FROM public.social_docs d WHERE d.name = 'social');
END;
$$;

REVOKE ALL ON public.social_docs FROM PUBLIC;
REVOKE ALL ON FUNCTION public.social_doc(text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.social_docs FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.social_doc(text) FROM %I', r);
        END IF;
    END LOOP;
    -- the posting run calls it with the public key alone
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        GRANT EXECUTE ON FUNCTION public.social_doc(text) TO anon;
    END IF;
END; $$;

COMMIT;
