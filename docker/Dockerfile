# Isomin runner: pytest, ruff, hypothesis and libfaketime (for --freeze-time).
# Build:  docker build -t isomin-runner docker/
# Extend per target project: FROM isomin-runner, then /venv/bin/pip install <that project's deps>.
# Pinned to what corpus/EVAL.md was recorded with: Python 3.12.16, ruff 0.17.6 (see requirements.txt).
FROM python:3.12.16-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# libfaketime is deliberately NOT version-pinned: it comes from Debian apt and follows the base image's release.
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends libfaketime >/dev/null \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN python -m venv /venv && /venv/bin/pip install -q --disable-pip-version-check -r /tmp/requirements.txt
ENV PATH=/venv/bin:$PATH PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
