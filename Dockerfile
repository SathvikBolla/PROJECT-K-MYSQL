FROM python:3.13-slim AS protected
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PK_ENV=production PK_WRITE_MODE=disabled PK_ML_ENABLED=0 \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
RUN useradd --create-home --uid 10001 project-k
COPY requirements.txt requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-ml.txt
COPY backend backend
COPY frontend frontend
USER project-k
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8000"]

FROM python:3.12-slim AS public
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PK_ENV=production PK_WRITE_MODE=disabled PK_ML_ENABLED=0
WORKDIR /app
RUN useradd --create-home --uid 10001 project-k
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY frontend frontend
USER project-k
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8000"]
