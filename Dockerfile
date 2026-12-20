FROM node:22-bookworm AS ui
WORKDIR /src
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ui/index.html ui/vite.config.js ./
COPY ui/src ./src
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/home/neuralforge XDG_RUNTIME_DIR=/home/neuralforge/.run \
    HUB_DATA=/app/var OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r requirements.txt && python -m pip check
ARG APP_UID=1000
ARG APP_GID=1000
RUN groupadd -g "$APP_GID" neuralforge && useradd -m -u "$APP_UID" -g neuralforge neuralforge && install -d -m 0700 -o neuralforge -g neuralforge /app/var /home/neuralforge/.run
COPY hub/ ./hub/
COPY docker/entrypoint.py ./
COPY --from=ui /src/dist ./ui/dist
EXPOSE 8090
ENTRYPOINT ["python", "/app/entrypoint.py"]
CMD ["python", "-m", "uvicorn", "hub.main:app", "--host", "0.0.0.0", "--port", "8090"]
