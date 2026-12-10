import os

import requests
import yaml
from PIL import Image

from agentpr.util import clamp


def load_config(path: str) -> dict:
    with open(os.path.expanduser(path)) as handle:
        return yaml.safe_load(handle)


def fetch_avatar(url: str, size: int) -> Image.Image:
    response = requests.get(url, timeout=clamp(size, 1, 30))
    return Image.frombytes("RGB", (size, size), response.content)
