CREATE TABLE IF NOT EXISTS identity_created_outbox (
    event_id uuid PRIMARY KEY,
    identity_id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    email varchar(150) NOT NULL,
    occurred_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_identity_created_outbox_pending
    ON identity_created_outbox (occurred_at, event_id);
