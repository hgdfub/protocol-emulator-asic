#!/bin/bash
# Runs a command unchanged: usage tools/hostguard/hostguard.sh CMD [ARG...]; the exit status is the command's.
# Scripts of this repository start their Python and test commands through this path. In the development
# repository the file of this name also set resource limits for the command; this one sets none.
[ $# -gt 0 ] || { echo "hostguard: no command" >&2; exit 2; }
exec "$@"
