#!/bin/sh
# Run from a Linux shell with local Docker Engine access.
set -eu
cd "$(dirname "$0")/tasks/meter-settlement"
docker version
python3 -c 'import socket, socketserver; print(socket.AF_UNIX, socketserver.ThreadingUnixStreamServer)'
export TMPDIR=/tmp
python3 qc.py
printf '%s\n' 'Docker checks passed. Review evidence/docker before starting fresh agents.'
if command -v harbor >/dev/null; then
    harbor --help
fi
