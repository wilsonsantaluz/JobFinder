FROM node:22-alpine AS web-build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run typecheck && npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN useradd --system --create-home --home-dir /var/lib/jobfinder --shell /usr/sbin/nologin jobfinder
WORKDIR /opt/jobfinder
COPY pyproject.toml ./
RUN pip install "fastapi>=0.115,<1.0" "uvicorn>=0.32,<1.0" "httpx>=0.27,<1.0"
COPY jobfinder ./jobfinder
COPY config ./config
COPY assets ./assets
COPY tests ./tests
COPY tools/check_guardrails.py ./tools/check_guardrails.py
COPY deploy/docker/forward.py /opt/forward.py
COPY --from=web-build /web/dist ./web/dist
RUN python tools/check_guardrails.py && python -m unittest discover -s tests && chown -R root:root /opt/jobfinder
USER jobfinder
VOLUME /var/lib/jobfinder
EXPOSE 18765
