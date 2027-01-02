# Identity provisioning

Auth creates identities. User owns the profiles and never reads Auth tables. After registration, Gateway may return 404 from `GET /api/v1/users/me` until the event arrives. Retry the read after a short delay. Registration does not backfill accounts created before the producer was deployed.

| Setting | Auth | User |
| --- | --- | --- |
| Broker | `KAFKA_BOOTSTRAP_SERVERS` | `Kafka__BootstrapServers` |
| Topic | `KAFKA_IDENTITY_TOPIC` | `Kafka__IdentityTopic` |
| Consumer group | | `Kafka__GroupId` |

Both services default to `localhost:9092` and `identity.created`. Production Compose uses `user-kafka:9092`. On the dev network use `kafka:19092` for both. Use separate topic and group names for temporary checks. The default group is `user-service`. Use a trusted Kafka network. The existing single broker allows topic creation and provides no replica redundancy.

The JSON event contains `eventId`, `identityId`, `tenantId`, `email`, nullable `displayName` and UTC `occurredAt`. Treat events as personal data. Auth sends no credentials. When no name is provided, User uses the local part of the email. Each event gets a fresh tenant scope. A single PostgreSQL insert ignores conflicts on the identity primary key, so retries preserve profile edits and tenant ownership. User commits the offset after insertion or a duplicate. Invalid events are skipped with their partition and offset logged. Processing failures retry after five seconds. A failed Kafka commit causes the consumer to rejoin and may replay an event.

## Startup and verification

Set `Database__MigrateOnStartup=true` to apply pending EF migrations before serving requests. This defaults to true in Development and is explicitly enabled in production Compose. The initial migration creates `user_profiles` and a tenant and display name index. Repeated startup preserves existing rows.

For read-only checks, verify HTTP health and confirm the following in the respective databases using their own credentials.

- In User, check `SELECT to_regclass('public.user_profiles');` and the initial entry in `"__EFMigrationsHistory"`.
- In Auth, check `SELECT count(*), min(occurred_at) FROM identity_created_outbox;`. Investigate sustained growth or old pending rows.
- On Kafka, describe `identity.created` and group `user-service` with the Kafka CLI. Check for an active consumer and review lag. An idle group may have no committed offsets before the first event. HTTP health alone does not prove delivery. Restore connectivity before Kafka retention expires. Keep offset resets and synthetic signups out of production smoke tests.
