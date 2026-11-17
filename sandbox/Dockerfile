# Isolated runner for model-written pandas code. See server.py and runner.py.
FROM python:3.12-slim

RUN pip install --no-cache-dir "pandas>=2.2,<3" "numpy>=2,<3" "openpyxl>=3.1,<4" \
    && useradd --system --uid 10001 --home-dir /nonexistent --shell /usr/sbin/nologin sandbox

WORKDIR /sandbox
COPY server.py runner.py ./

USER 10001
EXPOSE 8100
CMD ["python", "-I", "server.py"]
