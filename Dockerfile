FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir . fastapi "uvicorn[standard]" python-multipart google-cloud-firestore google-cloud-storage google-cloud-tasks
CMD exec uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8080}
