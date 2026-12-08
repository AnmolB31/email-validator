# Build the React app, then serve it with Caddy (automatic HTTPS) which also
# reverse-proxies /api, /docs and /health to the backend container.
FROM node:20-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Empty = same origin: the browser calls https://your-domain/api/...
ENV VITE_API_BASE_URL=""
# https://your-domain, for SEO tags, robots.txt and sitemap.xml (docker-compose passes it)
ARG SITE_URL=""
ENV VITE_SITE_URL=$SITE_URL
RUN npm run build

FROM caddy:2-alpine
COPY --from=build /src/dist /srv
COPY Caddyfile /etc/caddy/Caddyfile
