FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --prefer-binary --default-timeout=180 --retries=5 --no-cache-dir -r requirements.txt
COPY . .
# The final ZIP already contains the trained Stage-1 artifact. This command only
# bootstraps it if somebody intentionally removes the artifact.
RUN python -m training.bootstrap_stage1
EXPOSE 5000
CMD ["gunicorn", "-b", "0.0.0.0:5000", "--workers", "2", "--threads", "4", "--timeout", "120", "wsgi:app"]
