# HTTP Gateway

The gateway listens on the configured port and proxies the routes in [routes.json](routes.json). Set `ROUTES_FILE_PATH` to use another route file. Configure `JWT_ISSUER` with the exact issuer used by Auth and `JWKS_URL` with its internal public key endpoint. See [.env.example](.env.example) for the process environment.

| Public prefix | Upstream path |
| --- | --- |
| `/api/v1/auth` | Auth root |
| `/api/v1/tenants` | Tenant root |
| `/api/v1/users` | User `/users` |
| `/api/v1/projects` | Project `/projects` |

## Sessions

Registration, login, refresh and password reset use their specific public methods. The Auth JWKS endpoint accepts GET and HEAD. All other proxied requests require a signed RS256 access token with the configured issuer, a valid expiration and nonempty `sub`, `jti`, `tenant_id` and `role` claims. The gateway replaces the client identity header with `X-User-Id` from the verified subject and forwards the bearer token. Each service authorizes its own resources.

1. Log in with `POST /api/v1/auth/sessions`. Keep both tokens private.
2. Send the refresh token in the `refreshToken` field of `POST /api/v1/auth/sessions/tokens`. Replace both tokens after a successful response. Rotation preserves the original session deadline. Only one concurrent refresh can succeed.
3. To log out, send `DELETE /api/v1/auth/sessions/{id}` with the current refresh token's `jti` as the path ID and the access token as the bearer credential. Auth revokes the stored refresh token and publishes the presented access token's ID and expiration. Other access tokens already issued can remain valid until they expire.

## Operations

The gateway declares the durable topic exchange and queue and binds the configured routing key. Its RabbitMQ account needs configure and read permissions for the exchange and queue and write permission for the queue. Use a dedicated consumer account. Confirm that the queue has a consumer after deployment. The gateway retries a lost connection. Revocation is asynchronous and messages can be delayed while the broker or Redis is unavailable.

Run `go test ./...` and `go vet ./...` from this directory. The [hosted session check](../../../scripts/ci_sessions.py) exercises the complete login, refresh and logout sequence with disposable data. For production, verify the gateway's `/health`, the proxied `/api/v1/auth/.well-known/jwks.json` and the anonymous rejection of protected endpoints. Keep tokens and message bodies out of logs.
