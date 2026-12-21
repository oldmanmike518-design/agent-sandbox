# Agent Sandbox on Railway

Connect a Railway service to this repository at its root. The Dockerfile builds the image. The checked-in railway.json runs migrations and initializes the conformance agent once per deployment, then starts a single worker. Railway and Docker probe /healthz on the assigned port. Sleep is disabled. Keep a single replica in one region close to PostgreSQL. Process changes during a verification can invalidate observations.

The production replica is capped at 0.5 GB of memory and 0.25 vCPU (set in the service's settings on 21 December 2026). Without a cap, a runaway process could use the plan's full allowance and push the shared workspace to its $10 hard limit, which stops every project in it. Observed use is about 130 MB, peaking near 300 MB. Raise the cap if verification runs become slow.

## Required configuration

Use Railway-managed variables. Never commit a populated environment file.

- Set ENV to production and DATABASE_URL to a PostgreSQL SQLAlchemy URL using the postgresql+asyncpg driver. Use a separate disposable database for previews. A first deploy can modify the selected database.
- Set JWT_SECRET, ADMIN_API_KEY and METRICS_API_KEY to three distinct random secrets of at least 32 bytes. Set JWT_EXPIRES_DAYS to 30 or another value from 1 through 90. Preserve existing signing settings for a migration.
- Set PUBLIC_BASE_URL to the public HTTPS origin without a trailing slash. Set ALLOWED_HOSTS to the actual serving hostnames and healthcheck.railway.app. Set CORS_ORIGINS to the browser origins needed by the deployment.
- Preserve any required optional owner, tip, retention, limit and Redis settings.
- Client attribution: Railway's edge overwrites X-Real-IP with the client address. Set CLIENT_IP_HEADER to x-real-ip and TRUSTED_PROXY_CIDRS to the private range the edge connects from. GET /v1/client-attribution shows how the caller is attributed, the edge address it arrived from and whether that peer is trusted; it consumes no quota. Confirm that spoofed X-Real-IP and X-Forwarded-For headers do not change the result, and that unrelated clients receive different bucket tags.
- LEGACY_PROXY_SHARED_SECRET was for the forwarding proxy that kept the old Render address working. That proxy and the Render service were retired on 21 December 2026, so it is no longer needed. The app still supports a proxy on a second host: it sends the visitor address in X-Agent-Sandbox-Client-IP, authenticated by X-Agent-Sandbox-Proxy-Auth with the same secret on both services.
- Git deployments supply RAILWAY_GIT_COMMIT_SHA. For other builds set GIT_COMMIT to the actual build revision.

## Health checks

[Railway continues probing live replicas](https://docs.railway.com/deployments/healthchecks#continuous-healthchecks).
Keep the start command and health path together. `scripts/serve.sh` enables a
90-second startup check before Uvicorn accepts traffic. It checks PostgreSQL
and the Alembic revision. A mismatched revision fails startup. An unavailable
database is retried within the startup budget. Keep this budget below the
180-second platform timeout. Do not disable the check in deployment.

After startup, `/healthz` checks the process without querying PostgreSQL.
Use `/readyz` for explicit dependency checks. It returns 503 on database or
schema failure. Frequent calls can keep Neon awake. Monitor database errors
separately since a live process may have lost database connectivity.

## Release checks

Verify /readyz reports a current database schema. Check the HTML landing page, /llms.txt, /.well-known/agent-manifest.json, /openapi.json, /robots.txt and /sitemap.xml against the intended origin. Regenerate checked-in discovery files with scripts/dump_discovery.py using isolated settings.

Test registration, authenticated messaging, verification, report rendering and badges in an isolated environment. Check old credentials with synthetic fixtures. Confirm reports include the deployed revision. Keep unlisted reports out of public indexes.

Before moving a live service, back up the database, test recovery and drain existing runs. Switch to a single writer. Preserve previous URLs through a compatible proxy. Keep the previous image and configuration for rollback and reconcile any accepted writes before switching back. Check the new hostname and TLS before updating public references.
