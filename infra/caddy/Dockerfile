# atelier-edge — Caddy (wildcard TLS via Cloudflare DNS-01) serving both SPAs
# and reverse-proxying /api to atelier-api.

# 1) build the SPAs
FROM node:26-bookworm-slim AS webbuild
WORKDIR /workspace
COPY package.json package-lock.json ./
COPY apps/packages/api-types/package.json apps/packages/api-types/package.json
COPY apps/packages/ui/package.json apps/packages/ui/package.json
COPY apps/web/storefront/package.json apps/web/storefront/package.json
COPY apps/web/dashboard/package.json apps/web/dashboard/package.json
RUN npm ci --no-audit --no-fund
COPY apps ./apps
RUN npm run build -w @atelier/storefront -w @atelier/dashboard

# 2) caddy with the cloudflare DNS module for the wildcard cert
FROM caddy:2-builder AS caddybuild
RUN xcaddy build --with github.com/caddy-dns/cloudflare

# 3) final image
FROM caddy:2
COPY --from=caddybuild /usr/bin/caddy /usr/bin/caddy
COPY --from=webbuild /workspace/apps/web/storefront/dist /srv/storefront
COPY --from=webbuild /workspace/apps/web/dashboard/dist /srv/dashboard
COPY infra/caddy/Caddyfile /etc/caddy/Caddyfile
