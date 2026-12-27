# syntax=docker/dockerfile:1

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# psycopg[binary] and the ML wheels ship manylinux builds, so no compiler is
# needed. Keep the image small and reproducible.
COPY requirements.lock.txt ./
RUN pip install --upgrade pip && pip install -r requirements.lock.txt

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY scripts ./scripts

# Model artifacts and reports are bind-mounted in production compose so a
# retrain or odds snapshot survives container replacement. Run the API as an
# unprivileged user so a traversal/RCE bug cannot write to the app code or
# install packages.
RUN groupadd --system --gid 10001 palaro \
    && useradd --system --uid 10001 --gid palaro --home-dir /app \
        --shell /usr/sbin/nologin palaro \
    && mkdir -p /app/ml/model_artifacts /app/ml/reports \
    && chown -R palaro:palaro /app

USER palaro

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
