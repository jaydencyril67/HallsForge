FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/hallsforge
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir .
COPY server/worker/runner.py ./runner.py
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin hallsforge
USER 10001:10001
ENTRYPOINT ["python", "-I", "/opt/hallsforge/runner.py"]
