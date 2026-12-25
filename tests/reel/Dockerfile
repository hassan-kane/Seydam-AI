# Seydam et ses composants Python, pour tests/reel/machines_reel.py (construit depuis la racine du dépôt)
FROM python:3.12.12-slim-trixie
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check -q -r /tmp/requirements.txt pytest==8.4.2
COPY . /seydam
WORKDIR /seydam
ENV PYTHONUTF8=1 PYTHONPATH=/seydam SEYDAM_HOME=/donnees
