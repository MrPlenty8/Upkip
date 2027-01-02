FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/srv/.venv/bin:$PATH"
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache
# The app runs as an ordinary user, who must be able to read this whatever the umask was on the build machine.
COPY --chmod=755 . .
RUN useradd --system --uid 10001 upkip && mkdir -p /data && chown upkip /data
USER upkip
EXPOSE 8000
# Trust forwarded client addresses only from private networks (the web container or a proxy).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"]
ARG UPKIP_REVISION=development
ENV UPKIP_REVISION=$UPKIP_REVISION
