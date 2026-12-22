# The auditor's container image: Pi, and the programs its grep and find tools run (ripgrep, fd).
# Everything is installed at build time; an audit fetches nothing and has no network.
# After compute-workload-auditor@ad27a2c:auditor/pi/Dockerfile. The package pins are what Alpine
# 3.24 serves; it drops superseded versions, so a pin that fails to install needs bumping.
FROM alpine:3.24
RUN apk add --no-cache nodejs=24.24.0-r0 npm=11.12.1-r0 ripgrep=15.1.0-r0 fd=10.2.0-r3 socat \
    && npm install --global --no-fund --no-audit --ignore-scripts @earendil-works/pi-coding-agent@1.7.0 \
    && npm cache clean --force \
    && apk del --no-cache npm \
    && pi --version
COPY start.sh /usr/local/bin/start
COPY --chmod=755 search-all.sh /usr/local/bin/rg
COPY --chmod=755 search-all.sh /usr/local/bin/fd
COPY huggingface.ts /usr/local/lib/auditor/huggingface.ts
ENTRYPOINT ["sh", "/usr/local/bin/start"]
