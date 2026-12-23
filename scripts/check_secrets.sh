#!/usr/bin/env bash
# Fails when tracked files look like they contain credentials. Run from the repository root:
#   bash scripts/check_secrets.sh
set -euo pipefail

status=0

if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  echo "error: .env is tracked; it holds the database credentials and must stay untracked" >&2
  status=1
fi

# URLs with an inline password, except the documented placeholders and throwaway databases on this machine or in CI.
if git grep -nIE '[a-z0-9+]+://[^/@[:space:]:]+:[^/@[:space:]]+@' -- . ':(exclude)uv.lock' \
    | grep -vE 'USER:PASSWORD@|driver://user:pass@localhost/dbname|://[a-z0-9_]+:[^@[:space:]]+@(localhost|127\.0\.0\.1)[:/]'; then
  echo "error: a URL with an inline password is committed (see above)" >&2
  status=1
fi

# Neon passwords and endpoint hosts, and GitHub tokens.
if git grep -nIE 'npg_[A-Za-z0-9]{8,}|ep-[a-z0-9-]+\.[a-z0-9.-]*neon\.tech|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}' -- .; then
  echo "error: a Neon credential or host, or a GitHub token, is committed (see above)" >&2
  status=1
fi

if [ "$status" -eq 0 ]; then
  echo "No committed secrets found."
fi
exit "$status"
