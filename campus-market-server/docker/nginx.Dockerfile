FROM node:22-alpine AS web-builder
WORKDIR /app/web
COPY campus-market-web/package.json campus-market-web/package-lock.json ./
RUN npm ci
COPY campus-market-web/ ./
RUN npm run build

FROM node:22-alpine AS admin-builder
WORKDIR /app/admin
RUN corepack enable
COPY campus-market-admin/package.json campus-market-admin/pnpm-lock.yaml campus-market-admin/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY campus-market-admin/ ./
RUN pnpm run build

FROM nginx:1.27-alpine
COPY campus-market-server/docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=web-builder /app/web/dist /usr/share/nginx/html/web
COPY --from=admin-builder /app/admin/dist /usr/share/nginx/html/admin

EXPOSE 80
