FROM node:22-alpine AS build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM node:22-alpine
WORKDIR /web
COPY --from=build /web/dist ./dist
COPY web/server.mjs ./server.mjs
RUN chown -R node /web
USER node
EXPOSE 3000
CMD ["node", "server.mjs"]
