# python:3.12-slim is multi-arch (linux/arm64 included).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH

ARG UID=1000
ARG GID=1000

RUN pip install --no-cache-dir uv \
    && groupadd --gid ${GID} app \
    && useradd --uid ${UID} --gid ${GID} --create-home app \
    && mkdir -p /app /opt/venv /data/photos \
    && chown -R app:app /app /opt/venv /data

WORKDIR /app
USER app

# Dependencies live in /opt/venv (outside /app) so the dev bind mount of
# ./backend over /app does not hide them.
COPY --chown=app:app pyproject.toml uv.lock ./
RUN uv sync --frozen --no-cache

COPY --chown=app:app . .

EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
