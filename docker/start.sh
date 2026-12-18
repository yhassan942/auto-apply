#!/bin/sh
# Runs AIHawk in its Linux container. Arguments go to aihawk, e.g.:
#   docker/start.sh /resumes/cv.pdf      (a file in ~/Documents)
#   docker/start.sh --usage
#   docker/start.sh --build              (rebuild the image first, after changing dependencies)
# Watch the browser at http://localhost:6080
set -e
PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
# Run from the repository root, whatever folder the script is started from.
cd "$(dirname "$0")/.."
mkdir -p "$HOME/.aihawk"
if [ "$1" = "--build" ]; then
    shift
    docker compose -f docker/compose.yml build
fi
# Only one AIHawk can hold the viewer's port: clear any earlier run left behind (a closed terminal leaves its container up).
OLD=$(docker ps -aq --filter label=com.docker.compose.project=docker --filter label=com.docker.compose.oneoff=True)
[ -n "$OLD" ] && echo "Stopping an earlier AIHawk run..." && docker rm -f $OLD >/dev/null
exec docker compose -f docker/compose.yml run --rm --service-ports aihawk aihawk "$@"
