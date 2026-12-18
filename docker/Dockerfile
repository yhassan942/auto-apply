# AIHawk on Linux x86-64, so its browser (which has no Mac build) can send applications from a Mac.
# The browser draws on a virtual screen (Xvfb) that you watch and click from your own browser through noVNC:
#   http://localhost:6080
FROM --platform=linux/amd64 python:3.14-slim-trixie

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    DISPLAY=:99 \
    SCREEN_SIZE=1440x900x24 \
    TERM=xterm-256color \
    LANG=C.UTF-8

# Firefox's own libraries (the ones AIHawk's readiness check names), the virtual screen, a window manager, VNC and noVNC.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgtk-3-0t64 libasound2t64 libx11-xcb1 libdbus-glib-1-2 libxtst6 libpci3 libegl1 libgl1 \
        xvfb x11vnc fluxbox novnc websockify \
        fonts-dejavu fonts-liberation fonts-noto-color-emoji \
        ca-certificates curl tini procps \
    && rm -rf /var/lib/apt/lists/*

# tectonic, which typesets the tailored resume PDFs.
RUN cd /usr/local/bin && curl --proto '=https' --tlsv1.2 -fsSL https://drop-sh.fullyjustified.net | sh \
    && tectonic --version

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
# Dependencies first, so editing the code does not reinstall them. The source is mounted over /app at run time
# (see compose.yml), and the editable install makes those edits live without a rebuild.
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
RUN uv pip install --system -e .

COPY docker/entrypoint.sh /usr/local/bin/aihawk-entrypoint
RUN chmod +x /usr/local/bin/aihawk-entrypoint

EXPOSE 6080
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/aihawk-entrypoint"]
CMD ["aihawk"]
