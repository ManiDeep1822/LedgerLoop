-- Create separate migration (owner) and non-owner application roles
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ledgerloop_migrator') THEN
        CREATE ROLE ledgerloop_migrator WITH LOGIN PASSWORD 'migrator_dev_password';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ledgerloop_app') THEN
        CREATE ROLE ledgerloop_app WITH LOGIN PASSWORD 'app_dev_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$$;

GRANT ALL PRIVILEGES ON DATABASE ledgerloop_erp TO ledgerloop_migrator;
ALTER DATABASE ledgerloop_erp OWNER TO ledgerloop_migrator;
GRANT CONNECT ON DATABASE ledgerloop_erp TO ledgerloop_app;
GRANT USAGE ON SCHEMA public TO ledgerloop_app;
ALTER DEFAULT PRIVILEGES FOR ROLE ledgerloop_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ledgerloop_app;
ALTER DEFAULT PRIVILEGES FOR ROLE ledgerloop_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO ledgerloop_app;
