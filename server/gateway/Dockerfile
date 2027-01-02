FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir --no-deps .
COPY server/gateway/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY server/gateway/app.py ./app.py
COPY server/gateway/library.py ./library.py
COPY server/gateway/imagekit_textures.py ./imagekit_textures.py
COPY server/gateway/default_scripts/ ./default_scripts/
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000}"]
