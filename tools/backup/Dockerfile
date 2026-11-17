# Backup / restore / verify tool. Based on the Postgres image so pg_dump and
# pg_restore match the server version (16).
FROM postgres:16-alpine

RUN apk add --no-cache python3 py3-cryptography py3-boto3 py3-pytest

WORKDIR /tool
COPY backup.py test_backup.py ./
ENTRYPOINT ["python3", "/tool/backup.py"]
CMD ["--help"]
