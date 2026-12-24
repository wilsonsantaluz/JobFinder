FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
RUN useradd --system --create-home --home-dir /var/lib/jobfinder --shell /usr/sbin/nologin jobfinder
WORKDIR /opt/jobfinder
COPY pyproject.toml ./
COPY jobfinder ./jobfinder
COPY config ./config
COPY assets ./assets
COPY tests ./tests
COPY tools/check_guardrails.py ./tools/check_guardrails.py
COPY deploy/docker/forward.py /opt/forward.py
RUN python tools/check_guardrails.py && python -m unittest discover -s tests && chown -R root:root /opt/jobfinder
USER jobfinder
VOLUME /var/lib/jobfinder
EXPOSE 18765
