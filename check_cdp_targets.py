import urllib.request
import json

try:
    with urllib.request.urlopen("http://127.0.0.1:9222/json") as r:
        targets = json.loads(r.read().decode())
        print(f"Total targets: {len(targets)}")
        for t in targets:
            print(f"- Type: {t.get('type')}, Title: {t.get('title')}, URL: {t.get('url')[:80]}")
except Exception as e:
    print("Error:", e)
