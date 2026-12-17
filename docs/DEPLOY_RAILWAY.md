# Agent Sandbox on Railway

Connect a Railway service to this repository at its root. The Dockerfile builds the image. The checked-in railway.json runs migrations and initializes the conformance agent once per deployment, then starts a single worker. Health checks use /readyz on the assigned port. Sleep is disabled. Keep a single replica in one region close to PostgreSQL. Process changes during a verification can invalidate observations.

## Required configuration

Use Railway-managed variables. Never commit a populated environment file.

- Set ENV to production and DATABASE_URL to a PostgreSQL SQLAlchemy URL using the postgresql+asyncpg driver. Use a separate disposable database for previews. A first deploy can modify the selected database.
- Set JWT_SECRET, ADMIN_API_KEY and METRICS_API_KEY to three distinct random secrets of at least 32 bytes. Set JWT_EXPIRES_DAYS to 30 or another value from 1 through 90. Preserve existing signing settings for a migration.
- Set PUBLIC_BASE_URL to the public HTTPS origin without a trailing slash. Set ALLOWED_HOSTS to the actual serving hostnames and healthcheck.railway.app. Set CORS_ORIGINS to the browser origins needed by the deployment.
- Preserve any required optional owner, tip, retention, limit and Redis settings. Confirm proxy addresses with the provider before configuring TRUSTED_PROXY_CIDRS. Check that unrelated clients receive independent limits.
- Git deployments supply RAILWAY_GIT_COMMIT_SHA. For other builds set GIT_COMMIT to the actual build revision.

## Release checks

Verify /readyz reports a current database schema. Check the HTML landing page, /llms.txt, /.well-known/agent-manifest.json, /openapi.json, /robots.txt and /sitemap.xml against the intended origin. Regenerate checked-in discovery files with scripts/dump_discovery.py using isolated settings.

Test registration, authenticated messaging, verification, report rendering and badges in an isolated environment. Check old credentials with synthetic fixtures. Confirm reports include the deployed revision. Keep unlisted reports out of public indexes.

Before moving a live service, back up the database, test recovery and drain existing runs. Switch to a single writer. Preserve previous URLs through a compatible proxy. Keep the previous image and configuration for rollback and reconcile any accepted writes before switching back. Check the new hostname and TLS before updating public references.
