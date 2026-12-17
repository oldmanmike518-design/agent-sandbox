# render/legacy-proxy

This branch is deployed only to the original Render service so that
`https://agent-sandbox-xvx2.onrender.com` keeps working after the Agent Sandbox
moved to `https://sandbox.mikeslanger.com` on Railway. It contains no application
code. The application lives on `main`.

Behaviour:

- Forwards every method, path, query string, body, `Authorization` header and
  content type to the canonical origin, and returns its status code, headers and
  body unchanged. It does not redirect: non-browser clients and badges keep the
  URL they already use.
- Validates the canonical origin's TLS certificate for `sandbox.mikeslanger.com`.
  The destination is fixed in `Caddyfile`.
- Makes exactly one upstream attempt. A timed-out or interrupted write is never
  retried by the proxy.
- Refuses any request that already carries `X-Agent-Sandbox-Legacy-Proxy` with
  508, which stops a forwarding loop.
- Writes no access log.
- Answers `/__legacy-proxy/healthz` itself. Set it as the Render health check path
  so the proxy can deploy before, and independently of, the canonical origin.

Operating rules: keep Render auto-deploy off for this service and deploy a
specific reviewed commit of this branch manually. To restore the original
application, point the Render service back at `main` and deploy the last known
compatible app commit, after making sure only one application writes to the
database.

## Client attribution

The proxy sends the visitor address in `X-Agent-Sandbox-Client-IP`, read from `CF-Connecting-IP` (Render serves onrender.com through Cloudflare, which sets that header and rejects client copies; `X-Forwarded-For` ends in a Cloudflare server), together with `X-Agent-Sandbox-Proxy-Auth` taken from `LEGACY_PROXY_SHARED_SECRET`. Both headers always replace any client copy. The canonical service honours the address only when the same secret is configured there. Without it, legacy-host visitors are limited as one client: Render's egress address.

Per-request error logs are excluded, because they print request URIs that can contain unlisted report slugs.
