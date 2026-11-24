# python:3.12-slim is multi-arch (linux/arm64 included).
# Pinned by digest (the multi-arch index, so ARM64 still resolves): a rebuild
# gets exactly this image. To update: docker pull python:3.12-slim, then copy
# the new digest here (docker image inspect --format "{{index .RepoDigests 0}}").
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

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
# Downloads are kept in a build cache (not in the image), so a build that fails
# half-way on a slow link carries on where it stopped, and a later dependency
# change fetches only what is new. Few downloads at a time and a long timeout:
# the hospital's link is slow, and many parallel downloads stall each other.
#
# The largest packages are not downloaded here at all when ./run.sh has put
# them in backend/wheelhouse (scripts/fetch_wheels.py - see the README there):
# they are left out of `uv sync` and installed from the folder, checked
# against the hashes in uv.lock. With an empty folder this is a plain
# `uv sync --frozen`.
RUN --mount=type=cache,target=/tmp/uv-cache,uid=${UID},gid=${GID} \
    --mount=type=bind,from=wheelhouse,target=/wheelhouse \
    export UV_CACHE_DIR=/tmp/uv-cache UV_HTTP_TIMEOUT=300 UV_CONCURRENT_DOWNLOADS=3 \
    && uv export --frozen --no-emit-project --format requirements-txt -q -o /tmp/locked.txt \
    && python -c "import re, pathlib; \
names = sorted({re.sub(r'[-_.]+', '-', p.name.split('-')[0]).lower() for p in pathlib.Path('/wheelhouse').glob('*.whl')}); \
blocks = re.split(r'\n(?=\S)', pathlib.Path('/tmp/locked.txt').read_text()); \
pathlib.Path('/tmp/local.txt').write_text('\n'.join(b for b in blocks if b.split('==')[0].strip() in names) + '\n'); \
pathlib.Path('/tmp/skip').write_text(' '.join('--no-install-package ' + n for n in names))" \
    && uv sync --frozen $(cat /tmp/skip) \
    && if [ -s /tmp/skip ]; then \
         uv pip install --python /opt/venv/bin/python --no-index --no-deps --require-hashes \
           --find-links /wheelhouse -r /tmp/local.txt; \
       fi \
    && rm -f /tmp/locked.txt /tmp/local.txt /tmp/skip

COPY --chown=app:app . .

EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
