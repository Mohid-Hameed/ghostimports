try:
    import ujson as json
except ImportError:
    import json

import requests


def ping(url: str) -> int:
    return requests.head(url, timeout=5).status_code


def describe(url: str) -> str:
    return json.dumps({"url": url, "status": ping(url)})
