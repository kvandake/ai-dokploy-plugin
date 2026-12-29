#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
for python in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if "$python" -c 'import tomllib' >/dev/null 2>&1; then
    exec "$python" scripts/manage.py uninstall "$@"
  fi
done
echo 'Python 3.11+ is required.' >&2
exit 1
