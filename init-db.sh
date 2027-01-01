#!/bin/bash
set -e

# Fresh volumes run this automatically. Existing dev volumes can run just
# this section with --project-only, without changing any existing passwords.
: "${PROJECT_DB_PASSWORD:?Set PROJECT_DB_PASSWORD for the development project role}"
psql -X -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'PROJECT_SQL'
    \getenv project_password PROJECT_DB_PASSWORD
    SELECT format('CREATE ROLE project_user LOGIN PASSWORD %L', :'project_password')
    WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'project_user')\gexec

    SELECT 'CREATE DATABASE project_db OWNER project_user'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'project_db')\gexec

    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT FROM pg_database
            WHERE datname = 'project_db' AND pg_get_userbyid(datdba) = 'project_user'
        ) THEN
            RAISE EXCEPTION 'Check the existing owner of project_db before continuing';
        END IF;
    END
    $$;
PROJECT_SQL
if [ "${1:-}" = "--project-only" ]; then
    exit 0
fi

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    -- 1. Auth Service (User & DB)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${AUTH_DB_USER:-auth_user}') THEN
            CREATE ROLE ${AUTH_DB_USER:-auth_user} WITH LOGIN PASSWORD '${AUTH_DB_PASSWORD:-auth_pass}';
        END IF;
    END
    \$\$;

    SELECT 'CREATE DATABASE ${AUTH_DB_NAME:-auth_db} OWNER ${AUTH_DB_USER:-auth_user}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${AUTH_DB_NAME:-auth_db}')\gexec

    GRANT ALL PRIVILEGES ON DATABASE ${AUTH_DB_NAME:-auth_db} TO ${AUTH_DB_USER:-auth_user};

    -- 2. Tenant Service (User & DB)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${TENANT_DB_USER:-tenant_user}') THEN
            CREATE ROLE ${TENANT_DB_USER:-tenant_user} WITH LOGIN PASSWORD '${TENANT_DB_PASSWORD:-tenant_pass}';
        END IF;
    END
    \$\$;

    SELECT 'CREATE DATABASE ${TENANT_DB_NAME:-tenant_db} OWNER ${TENANT_DB_USER:-tenant_user}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${TENANT_DB_NAME:-tenant_db}')\gexec

    GRANT ALL PRIVILEGES ON DATABASE ${TENANT_DB_NAME:-tenant_db} TO ${TENANT_DB_USER:-tenant_user};

    -- 3. User Service (User & DB)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${USER_DB_USER:-user_user}') THEN
            CREATE ROLE ${USER_DB_USER:-user_user} WITH LOGIN PASSWORD '${USER_DB_PASSWORD:-user_pass}';
        END IF;
    END
    \$\$;

    SELECT 'CREATE DATABASE ${USER_DB_NAME:-user_db} OWNER ${USER_DB_USER:-user_user}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${USER_DB_NAME:-user_db}')\gexec

    GRANT ALL PRIVILEGES ON DATABASE ${USER_DB_NAME:-user_db} TO ${USER_DB_USER:-user_user};
        -- 4. Permission Service (User & DB)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${PERMISSION_DB_USER:-permission_user}') THEN
            CREATE ROLE ${PERMISSION_DB_USER:-permission_user} WITH LOGIN PASSWORD '${PERMISSION_DB_PASSWORD:-permission_pass}';
        END IF;
    END
    \$\$;

    SELECT 'CREATE DATABASE ${PERMISSION_DB_NAME:-permission_db} OWNER ${PERMISSION_DB_USER:-permission_user}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${PERMISSION_DB_NAME:-permission_db}')\gexec

    GRANT ALL PRIVILEGES ON DATABASE ${PERMISSION_DB_NAME:-permission_db} TO ${PERMISSION_DB_USER:-permission_user};

    -- 5. SpiceDB (User & DB)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${SPICEDB_DB_USER:-spicedb_user}') THEN
            CREATE ROLE ${SPICEDB_DB_USER:-spicedb_user} WITH LOGIN PASSWORD '${SPICEDB_DB_PASSWORD:-spicedb_pass}';
        END IF;
    END
    \$\$;

    SELECT 'CREATE DATABASE ${SPICEDB_DB_NAME:-spicedb} OWNER ${SPICEDB_DB_USER:-spicedb_user}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${SPICEDB_DB_NAME:-spicedb}')\gexec

    GRANT ALL PRIVILEGES ON DATABASE ${SPICEDB_DB_NAME:-spicedb} TO ${SPICEDB_DB_USER:-spicedb_user};
EOSQL
