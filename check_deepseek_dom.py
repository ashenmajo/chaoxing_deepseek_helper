from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ds_page = None
    for pg in b.contexts[0].pages:
        if "deepseek" in pg.url.lower():
            ds_page = pg
            break
            
    if not ds_page:
        print("No DeepSeek page found")
        sys.exit(1)
        
    print("Found DeepSeek page:", ds_page.url)
    
    # 1. Print all markdown elements
    res = ds_page.evaluate("""() => {
        const allMarkdowns = Array.from(document.querySelectorAll('.ds-markdown, [class*="markdown"]'));
        return allMarkdowns.map((el, i) => ({
            i: i,
            cls: el.className,
            text: el.innerText,
            parentCls: el.parentElement ? el.parentElement.className : ''
        }));
    }""")
    print(f"Total markdown elements: {len(res)}")
    for item in res:
        print(f"\n--- Markdown [{item['i']}] ({item['cls']}) ---")
        print(item['text'][:300])
