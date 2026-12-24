"""Check whether Neon's Data API and Neon Auth still answer for the project's database. Prints no host name.

    uv run --env-file .env python scripts/check_neon_services.py

The project uses neither service; both should be turned off in the Neon console (docs/security.md, "Neon Data API
grants"). This derives their addresses from DATABASE_URL's endpoint and sends one GET to each. It connects to no
database and changes nothing. Exit status 0 when both are off, 1 when either still answers.
"""

import os
import re
import sys
import urllib.error
import urllib.request

from sqlalchemy.engine import make_url


def answer(url: str) -> tuple[int | None, str]:
    """The HTTP status and the start of the body; (None, reason) when nothing answers."""
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read(200).decode(errors="ignore")
    except urllib.error.HTTPError as error:
        return error.code, error.read(200).decode(errors="ignore")
    except (urllib.error.URLError, TimeoutError) as error:
        return None, type(error).__name__


def main() -> int:
    url = make_url(os.environ["DATABASE_URL"])
    match = re.match(r"(ep-[a-z0-9-]+?)(?:-pooler)?\.(.+)$", url.host or "")
    if match is None:
        sys.exit("DATABASE_URL is not a Neon connection string")
    endpoint, domain, database = match[1], match[2], url.database or "neondb"
    data_api_status, data_api_body = answer(f"https://{endpoint}.apirest.{domain}/{database}/rest/v1/")
    auth_status, auth_body = answer(f"https://{endpoint}.neonauth.{domain}/{database}/auth/ok")
    data_api_on = data_api_status == 200 or (data_api_status == 401 and "PGRST" in data_api_body)
    auth_on = auth_status == 200 and '"ok"' in auth_body
    print(f"Data API:   {'ON' if data_api_on else 'off'} (HTTP {data_api_status if data_api_status else data_api_body})")
    print(f"Neon Auth:  {'ON' if auth_on else 'off'} (HTTP {auth_status if auth_status else auth_body})")
    return 1 if data_api_on or auth_on else 0


if __name__ == "__main__":
    sys.exit(main())
