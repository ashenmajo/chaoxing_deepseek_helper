from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    for i, c in enumerate(b.contexts):
        print(f"Context [{i}]:")
        for j, pg in enumerate(c.pages):
            print(f"  Page [{j}]: {pg.url}")
