FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    patch \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN git clone https://github.com/pallets/click.git /app \
    && git checkout 934813e4d421071a1b3db3973c02fe2721359a6e

RUN python -m pip install --no-cache-dir flit-core==3.10.1 pytest==8.3.4 \
    && python -m pip install --no-cache-dir --no-build-isolation -e .
