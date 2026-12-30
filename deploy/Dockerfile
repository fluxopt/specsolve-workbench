# The workbench with its page, and git and gh, over a project that `serve.sh` clones.
FROM node:22 AS page
WORKDIR /build/page
COPY page/package.json page/package-lock.json ./
RUN npm ci
COPY page ./
RUN npm run build

# This image has git, and the smaller one of Python has not.
FROM python:3.13
ARG GH=2.108.0
RUN system=linux_$(dpkg --print-architecture) \
    && curl -fsSL "https://github.com/cli/cli/releases/download/v$GH/gh_${GH}_$system.tar.gz" \
    | tar -xz --strip-components=2 -C /usr/local/bin "gh_${GH}_$system/bin/gh"
RUN pip install --no-cache-dir uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --no-cache
COPY src src
COPY --from=page /build/src/workbench/page src/workbench/page
RUN uv sync --locked --no-dev --no-editable --no-cache
COPY deploy/serve.sh /usr/local/bin/serve.sh

# git asks gh for the key, which gh has in GH_TOKEN. Whoever a commit is by is its author, and the server is its committer.
RUN git config --system credential.https://github.com.helper '!gh auth git-credential' \
    && git config --system user.name workbench \
    && git config --system user.email workbench@localhost \
    && useradd --create-home workbench \
    && install -d -o workbench /data
USER workbench
VOLUME /data
CMD ["sh", "/usr/local/bin/serve.sh"]
