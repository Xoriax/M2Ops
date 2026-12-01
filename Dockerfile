# Etape 1 : Cronicle (planificateur) construit avec Node
FROM node:22-slim AS cronicle-build
ARG CRONICLE_VERSION=0.9.145
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/cronicle
RUN curl -fsSL https://github.com/jhuckaby/Cronicle/archive/refs/tags/v${CRONICLE_VERSION}.tar.gz \
    | tar xz --strip-components 1 \
    && npm install \
    && node bin/build.js dist \
    && cp sample_conf/config.json conf/config.json \
    && rm -rf node_modules/.cache docs sample_conf

# Etape 2 : image d'execution (Python + binaire Node pour Cronicle), utilisateur non root
FROM python:3.12-slim AS runtime
ENV TZ=Europe/Paris \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    HOSTNAME=cronicle
# procps fournit /bin/ps, que Cronicle utilise pour suivre les jobs
RUN apt-get update && apt-get install -y --no-install-recommends procps \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 app
COPY --from=cronicle-build /usr/local/bin/node /usr/local/bin/node
# proprietaire fixe des la copie : un "chown -R" ulterieur dupliquerait les fichiers dans une nouvelle couche
COPY --from=cronicle-build --chown=app:app /opt/cronicle /opt/cronicle
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# modele d'embedding telecharge a la construction, a la revision fixee dans la config : les runs restent hors ligne
ENV HF_HOME=/opt/hf
COPY config/clustering.yaml ./config/clustering.yaml
RUN python -c "import yaml; from sentence_transformers import SentenceTransformer; m = yaml.safe_load(open('config/clustering.yaml'))['modele']; SentenceTransformer(m['nom'], revision=m['revision'])"     && chmod -R a+rX /opt/hf
ENV HF_HUB_OFFLINE=1
COPY --chown=app:app config ./config
COPY --chown=app:app src ./src
COPY --chown=app:app infra ./infra
RUN chmod +x infra/cronicle/entrypoint.sh \
    && mkdir -p /app/data /opt/cronicle/data /opt/cronicle/logs /opt/cronicle/queue \
    && chown app:app /app /app/data /opt/cronicle/data /opt/cronicle/logs /opt/cronicle/queue
# version du code, enregistree dans chaque run de themes (la CI passe le sha du commit)
ARG GIT_SHA=dev
ENV GIT_SHA=$GIT_SHA
USER app
EXPOSE 3012
ENTRYPOINT ["./infra/cronicle/entrypoint.sh"]

# Etape 3 (dev et CI) : runtime + outils de test et de lint
FROM runtime AS dev
USER root
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY --chown=app:app tests ./tests
COPY --chown=app:app docs/qualite.md ./docs/qualite.md
COPY --chown=app:app pytest.ini ruff.toml ./
USER app

# L'image publiee par la CI est "runtime" (--target runtime) ; "dev" sert a bin/dev et bin/test.
