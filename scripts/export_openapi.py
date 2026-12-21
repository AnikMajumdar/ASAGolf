"""Write the API's OpenAPI spec to frontend/src/lib/api/openapi.json, from which the frontend's types are generated
(`npm run gen:api` in frontend/). CI regenerates both and fails if they differ from the committed files, so the
dashboard's types cannot drift from the API contract. Needs no database.

    uv run python scripts/export_openapi.py
"""

import json
from pathlib import Path

from asa_golf.api import create_app

OUTPUT = Path(__file__).resolve().parents[1] / "frontend/src/lib/api/openapi.json"


def main() -> None:
    spec = create_app().openapi()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(OUTPUT.parents[4])} ({len(spec['paths'])} paths)")


if __name__ == "__main__":
    main()
