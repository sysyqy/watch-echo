# 阶段 1：构建前端静态资源
FROM node:22-alpine AS web-builder
WORKDIR /build/web
COPY web/package.json web/package-lock.json* ./
RUN npm ci || npm install
COPY web/ ./
RUN npm run build

# 阶段 2：构建 Python 运行镜像
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BILI_ECHO_HOST=0.0.0.0 \
    BILI_ECHO_PORT=18765 \
    BILI_ECHO_DATA_DIR=/app/data \
    BILI_ECHO_LOGS_DIR=/app/logs \
    BILI_ECHO_EXPORTS_DIR=/app/exports

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/
COPY docs/ ./docs/
COPY config/ ./config/
COPY --from=web-builder /build/src/bili_echo/static/ ./src/bili_echo/static/

RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir .

VOLUME ["/app/data", "/app/logs", "/app/exports"]
EXPOSE 18765

CMD ["watch-echo", "--host", "0.0.0.0", "--port", "18765"]
