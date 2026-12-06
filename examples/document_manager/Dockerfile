FROM python:3.11-slim-bookworm

RUN groupadd --system --gid 10001 documents && useradd --system --uid 10001 --gid 10001 documents && mkdir -p /data && chown 10001:10001 /data
WORKDIR /app
COPY app.py /app/app.py
COPY static/ /app/static/
ENV DOCUMENT_MANAGER_DATA=/data DOCUMENT_MANAGER_HOST=0.0.0.0 DOCUMENT_MANAGER_PORT=8000
USER 10001:10001
EXPOSE 8000
CMD ["python3", "app.py"]
