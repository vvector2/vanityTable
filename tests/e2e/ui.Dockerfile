# UI dev server for the end-to-end test (tests/e2e/docker-compose.yml). Build context: ui/.
# The Vite dev server, not a production build, so the VITE_* settings are read at start-up
# from the container environment.
FROM node:22-slim

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .

EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173", "--strictPort"]
