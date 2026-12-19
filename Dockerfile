FROM python:3.12-slim
WORKDIR /app
COPY *.py production.html ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 BT_HOST=0.0.0.0 BT_DEMO=0
EXPOSE 8000
CMD ["python", "start_staging.py"]
