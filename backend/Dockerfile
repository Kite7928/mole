# 阶段 1:Docker Compose 部署使用的后端镜像
# 目标:单阶段构建 + 依赖缓存友好 + 支持 alembic 与 uvicorn 双入口

FROM python:3.11-slim

# 基础环境:避免 pyc 与 stdout 缓冲阻塞日志采集
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 系统依赖:psycopg 需要 libpq,Playwright/图像库需要一些运行时
# 保持镜像精简,只装运行必需
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        libpq-dev \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# 先拷贝 requirements 单独一层,利用 Docker 缓存
COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

# 再拷贝业务代码
COPY . ./

# 暴露 FastAPI 端口
EXPOSE 8000

# 默认命令:先执行 Alembic 迁移,再启动 uvicorn
# 生产可通过 docker-compose command 覆盖
CMD ["sh", "-c", "alembic -c alembic.ini upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
