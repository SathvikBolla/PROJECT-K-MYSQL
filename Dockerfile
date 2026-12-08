FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PK_ENV=production
WORKDIR /app
RUN useradd --create-home --uid 10001 project-k
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY frontend frontend
USER project-k
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8000"]
