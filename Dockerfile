# syntax=docker/dockerfile:1
# 单容器镜像：先构建前端静态文件，再运行 FastAPI；后端同源托管前端与接口。
# 默认监听 7860（魔搭创空间要求 0.0.0.0:7860；若平台注入 PORT 则优先用 PORT，如 Render）。
# 本地构建：docker build -t tripick . && docker run -p 8000:7860 --env-file .env tripick

FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# 前端地图 key 在构建时注入；留空则地图降级为路线示意
ARG VITE_TENCENT_MAP_KEY=
ENV VITE_TENCENT_MAP_KEY=${VITE_TENCENT_MAP_KEY}
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TRIPICK_FRONTEND_DIST=/app/frontend/dist
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY knowledge ./knowledge
# 提示词唯一维护源：运行期 app/agent/prompts.py 会按标题读取它
COPY docs/prompts.md ./docs/prompts.md
COPY --from=frontend /frontend/dist ./frontend/dist
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.api.main:app --host 0.0.0.0 --port ${PORT:-7860} --proxy-headers"]
