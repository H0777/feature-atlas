FROM node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS tooling
WORKDIR /opt/atlas
COPY package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
FROM python:3.14-slim-bookworm@sha256:4d84f2ac464feeb211ba2fdc3e8766446938404b01ab71b16171404119d20b85
COPY --from=tooling /usr/local/bin/node /usr/local/bin/node
COPY --from=tooling /opt/atlas /opt/atlas
ENV PATH="/opt/atlas/node_modules/.bin:${PATH}"
USER 65534:65534
WORKDIR /tmp
