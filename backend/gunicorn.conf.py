import os

# Render free-tier (0.1 vCPU / 512MB RAM) Gunicorn production configuration.
# Prevents 30-second worker SIGKILL (502 Bad Gateway) during multi-form HEIC decoding and OCR.
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 120
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
