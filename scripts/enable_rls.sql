-- Active la sécurité par ligne (RLS) sur toutes les tables du schéma public de Supabase.
-- À coller dans Supabase > SQL Editor > Run. Idempotent : peut être relancé après chaque ajout de table.
--
-- Effet : l'API publique de Supabase (clé « anon ») ne peut plus lire ni écrire ces tables, faute de politique.
-- La plateforme n'est pas touchée : elle se connecte avec le rôle « postgres » (chaîne DATABASE_URL), qui contourne RLS.
DO $$
DECLARE t text;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
  END LOOP;
END $$;

-- Vérification : toutes les lignes doivent afficher rowsecurity = true
SELECT tablename, rowsecurity FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;
