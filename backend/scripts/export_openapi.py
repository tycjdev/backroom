"""Writes the OpenAPI document so the front end can generate its types."""

import json
import sys

from backroom.main import create_app

json.dump(create_app().openapi(), open(sys.argv[1], "w"), indent=1)
