"""Container health check: exit 0 when GET /health on the local port answers 200.

Used as: python /app/scripts/healthcheck.py
Standard library only, because the runtime image has no curl or wget.
"""

import os
import sys
import urllib.request

port = os.environ.get("PORT", "8000")

try:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
