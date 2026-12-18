#!/bin/sh
# Starts the virtual screen and the viewer, then runs the command given (aihawk by default) in the foreground.
set -e

rm -f /tmp/.X99-lock /tmp/.X11-unix/X99
Xvfb :99 -screen 0 "$SCREEN_SIZE" -nolisten tcp >/tmp/xvfb.log 2>&1 &
for _ in $(seq 1 50); do
    [ -e /tmp/.X11-unix/X99 ] && break
    sleep 0.1
done

fluxbox >/tmp/fluxbox.log 2>&1 &
# VNC listens inside the container only; the host reaches it through noVNC, published on 127.0.0.1 alone (compose.yml).
x11vnc -display :99 -forever -shared -nopw -localhost -quiet >/tmp/x11vnc.log 2>&1 &
# The viewer opens connected and scaled to fit the window: the whole page shows, with no part cut off.
VIEWER="vnc.html?autoconnect=1&resize=scale&reconnect=1"
printf '<!DOCTYPE html><meta http-equiv="refresh" content="0; url=%s">\n' "$VIEWER" > /usr/share/novnc/index.html
websockify --web /usr/share/novnc 6080 localhost:5900 >/tmp/novnc.log 2>&1 &

echo "AIHawk browser window: open http://localhost:6080 on your Mac to watch (and click in) it."
exec "$@"
