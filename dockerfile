FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    nodejs \
    npm && \
    npm install -g prisma && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN python -m venv /venv
ENV PATH="/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install -r requirements.txt && \
    pip show prisma

COPY . .

ENV DATABASE_URL="postgresql://user:password@localhost:5432/db"

COPY ./app/db/master_prisma /app/app/db/master_prisma
COPY ./app/db/tenant_prisma /app/app/db/tenant_prisma
RUN python -m prisma py fetch

WORKDIR /app/app/db/master_prisma
RUN python -m prisma generate --schema=schema.prisma

WORKDIR /app/app/db/tenant_prisma
RUN python -m prisma generate --schema=schema.prisma

RUN mkdir -p /app/app/prisma-bin && \
    cp -r /root/.cache/prisma-python/binaries/* /app/app/prisma-bin

WORKDIR /app

FROM python:3.12-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    ca-certificates \
    openssl && \
    update-ca-certificates && \
    rm -rf /var/lib/apt/lists/*

RUN addgroup --system app && adduser --system --group app

WORKDIR /app

COPY --from=builder --chown=app:app /venv /venv
COPY --from=builder --chown=app:app /app /app

USER app

ENV PATH="/venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PRISMA_QUERY_ENGINE_BINARY="/app/app/prisma-bin/5.17.0/393aa359c9ad4a4bb28630fb5613f9c281cde053/node_modules/prisma/query-engine-debian-openssl-3.0.x"

EXPOSE 8000

CMD ["gunicorn", "-k", "uvicorn.workers.UvicornWorker", "-w", "2", "--timeout", "120", "--graceful-timeout", "30", "--access-logfile", "-","--error-logfile", "-", "--capture-output", "--forwarded-allow-ips", "*", "-b", "0.0.0.0:8000", "app.main:app"]
