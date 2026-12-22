"""Print the API's OpenAPI schema (web/ generates its TypeScript types from it, ADR-043).

    uv run python scripts/export_openapi.py > /tmp/openapi.json

Builds the app without starting it or touching the database.
"""

import json

from chess_analytics.api.app import create_app
from chess_analytics.config import Settings

# Never connected to: the schema doesn't depend on the database.
settings = Settings(database_url="postgresql+psycopg://unused@localhost/unused", _env_file=None)
print(json.dumps(create_app(settings).openapi(), indent=2))
