"""Exercise the homepage with simulated responses, including every form."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

root = Path.cwd()
origin = "https://preview.invalid/"
forms = {
    "idea": {"title": "Test task", "detail": "Test friction"},
    "contact": {"name": "Test", "email": "test@example.invalid", "message": "Test only"},
    "waitlist": {"email": "test@example.invalid"},
}

def run(browser, width, root, product=False):
    context = browser.new_context(viewport={"width": width, "height": 900},
                                  service_workers="block", reduced_motion="reduce")
    calls, errors = [], []
    def intercept(route):
        request = route.request
        url = urlsplit(request.url)
        if request.url.startswith(origin):
            path = (root / (url.path.lstrip("/") or "index.html")).resolve()
            if path.is_dir():
                path = (path / "index.html").resolve()
            if path.is_relative_to(root) and path.is_file():
                return route.fulfill(path=str(path))
        if url.hostname and url.hostname.endswith(".supabase.co") and url.path == "/rest/v1/rpc/discovery":
            headers = {"access-control-allow-origin": origin.rstrip("/"),
                       "access-control-allow-methods": "POST, OPTIONS",
                       "access-control-allow-headers": "apikey,content-type"}
            if request.method == "OPTIONS":
                return route.fulfill(status=204, headers=headers)
            data = request.post_data_json
            calls.append(data["op"])
            if data["op"] == "vote":
                item = data["data"]
                return route.fulfill(headers=headers, json={item["title"]: {"active":item["active"],"count":int(item["active"])}})
            return route.fulfill(headers=headers, json={"ok": True})
        route.abort()
    context.route("**/*", intercept)
    page = context.new_page()
    page.set_default_timeout(5000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(origin)
    expect(page.locator("h1")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    if width < 600:
        menu = page.locator("#mobile-menu")
        menu.press("Enter")
        expect(page.locator("#mobile-nav-panel")).to_be_visible()
        menu.press("Enter")
        expect(page.locator("#mobile-nav-panel")).to_be_hidden()
    page.locator("#theme-toggle").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    for name, fields in forms.items():
        if name != "waitlist":
            header = ".nav-actions"
            if width < 600:
                header = "#mobile-nav-panel"
                if menu.get_attribute("aria-expanded") != "true":
                    menu.click()
            opener = "[data-open-contact]" if name == "contact" else "[data-open-modal]"
            page.locator(header + " " + opener).click()
        form = page.locator("#waitlist" if name == "waitlist" else "#"+name+"-form")
        for field, value in fields.items():
            form.locator('[name="'+field+'"]').fill(value)
        form.locator('[type="submit"]').click()
        expect(form.locator(".form-message")).to_contain_text("launch list" if name=="waitlist" else "Thank you")
        if name != "waitlist":
            page.keyboard.press("Escape")
            expect(form).to_be_hidden()
    button = page.locator(".vote").first
    for state in ["true", "false"]:
        button.click()
        expect(button).to_have_attribute("aria-pressed", state)
    assert calls.count("vote")==2 and all(calls.count(name)==1 for name in forms)
    assert not errors, "JavaScript error"
    if product:
        page.locator("a[href='/products/check/']").click()
        expect(page.locator("h1")).to_have_text("Test & Verify")
        expect(page.locator("a.primary")).to_have_attribute("href","https://example.invalid/list")
        expect(page.get_by_text("Get support")).to_have_attribute("href","mailto:test@example.invalid?subject=Test%20%26%20Verify%20support")
        assert page.evaluate("document.images[0].naturalWidth>0 && document.documentElement.scrollWidth <= innerWidth+1")
        page.get_by_text("All products").click()
        expect(page.locator("#products")).to_be_visible()
        print("Passed temporary product and support routing at",width)
    print("Passed navigation, layout, theme, forms and voting at", width)
    context.close()

with sync_playwright() as p:
    browser=p.chromium.launch(channel="chrome",args=["--disable-background-networking","--host-resolver-rules=MAP * ~NOTFOUND"])
    for width in [390,1440]:
        run(browser,width,root)
    from tempfile import TemporaryDirectory
    from catalog import build
    import json, shutil, subprocess, sys
    with TemporaryDirectory() as tmp:
        d=Path(tmp)
        registry=d/"entries.json"
        item=dict(approved=True,slug="check",name="Test & Verify",audience="QA",
                  benefit="Verify a test page.",availability="waitlist",
                  action="https://example.invalid/list",support="test@example.invalid",
                  screenshot="image.png",social="image.png",alt="Test image")
        shutil.copyfile(root/"preview.png",d/"image.png")
        registry.write_text(json.dumps([item,dict(item,approved=False,slug="unlisted",name="Unlisted draft")]))
        site=d/"output"
        build(root,registry,site)
        assert not (site/"products/unlisted").exists()
        assert "Unlisted draft" not in (site/"index.html").read_text()
        assert "unlisted" not in (site/"sitemap.xml").read_text()
        assert "/products/check/" in (site/"sitemap.xml").read_text()
        subprocess.run([sys.executable, ".github/check.py", str(site)],check=True)
        for width in [390,1440]:
            run(browser,width,site,product=True)
        registry.write_text(json.dumps([dict(item,approved=False)]))
        build(root,registry,d/"empty")
        for name in ["index.html","sitemap.xml"]:
            assert (root/name).read_bytes()==(d/"empty"/name).read_bytes()
    browser.close()
