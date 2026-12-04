-- Runs once on first Postgres container init (docker-compose volume empty).
-- App schema is owned by Alembic; this file only sets extensions / roles hygiene.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Helpful comment for operators connecting via GUI tools
COMMENT ON DATABASE vali_mail IS 'Vali-Mail production-style database (local Docker)';
