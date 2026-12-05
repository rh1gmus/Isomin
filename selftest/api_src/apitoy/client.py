import json
import urllib.request


def fetch_items(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return json.loads(r.read())["items"]


def count(url):
    return len(fetch_items(url))
