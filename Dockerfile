FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir cryptography==46.0.4 boto3==1.43.18
COPY *.py production.html tryout.html league.js ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 BT_HOST=0.0.0.0 BT_DEMO=0
EXPOSE 8000
CMD ["python", "start_staging.py"]
