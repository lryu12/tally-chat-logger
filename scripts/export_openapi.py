"""Write the API's OpenAPI schema to web/src/api/openapi.json.

The front end turns that file into TypeScript types (`npm run types` in web/), so a
renamed or retyped field in the API breaks the front end's build instead of showing
up as a blank in the browser. CI regenerates both and fails if they differ from what
is committed.

    uv run python scripts/export_openapi.py
"""

import json
from pathlib import Path

from tally_chat_logger.app import app

OUT = Path(__file__).resolve().parent.parent / "web" / "src" / "api" / "openapi.json"


def main() -> None:
    # app.openapi() builds the schema even though the public /openapi.json route is
    # off. Sorted keys keep the output stable, so a diff means a real change.
    schema = app.openapi()
    OUT.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")
    print(f"wrote {OUT.relative_to(Path.cwd())}")


if __name__ == "__main__":
    main()
