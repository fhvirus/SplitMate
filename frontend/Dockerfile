# Dev image for the web app. Only dependencies are baked in; docker-compose.yml
# mounts src/, index.html and vite.config.js, and Vite hot-reloads them.
# Rebuild only when package.json changes:  docker compose up -d --build
FROM node:20-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
