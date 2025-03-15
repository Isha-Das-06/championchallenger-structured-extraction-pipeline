# Stage 1: build the React dashboard
FROM node:20-slim AS dashboard
WORKDIR /build
COPY dashboard/package.json dashboard/package-lock.json* ./
RUN npm install
COPY dashboard/ ./
RUN npm run build

# Stage 2: Python runtime serving API + static dashboard
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=dashboard /build/dist ./dashboard/dist
EXPOSE 8000
# seed on first boot (idempotent enough for a demo container), then serve
CMD ["sh", "-c", "python -m scripts.seed && uvicorn serving.app:app --host 0.0.0.0 --port 8000"]
