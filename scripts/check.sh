#!/bin/bash
# Check that deploy.py still compiles. Exit 2 on failure so a Claude session
# that tried to stop goes back and fixes it.
cd "$(dirname "$0")/.." || exit 2
if [ "$1" = "--hook" ]; then cat >/dev/null; [ -z "$(git status --porcelain)" ] && [ "$(git rev-list --count origin/main..HEAD 2>/dev/null || echo 0)" = 0 ] && exit 0; fi
python3 -c "import ast,sys; ast.parse(open('deploy.py').read())" && echo "ok    deploy.py compiles" && exit 0
echo "FAIL  deploy.py does not compile" >&2; exit 2
