import requests


def ping(url: str) -> int:
    return requests.head(url, timeout=5).status_code
