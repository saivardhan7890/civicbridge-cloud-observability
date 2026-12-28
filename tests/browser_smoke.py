"""Browser smoke test, run by CI after installing Playwright Chromium."""
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as temp:
    env=dict(os.environ,SQLITE_PATH=temp+"/browser.db",COOKIE_SECURE="0",PORT="5050")
    env.pop("DB_HOST",None)
    env.pop("APP_ORIGIN",None)
    subprocess.run([sys.executable,"-m","backend.manage","seed"],check=True,env=env)
    server=subprocess.Popen([sys.executable,"-m","backend.app"],env=env)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen("http://127.0.0.1:5050/api/health",timeout=1).close()
                break
            except Exception:
                time.sleep(.25)
        else:
            raise RuntimeError("Local browser test server did not start.")
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page(viewport={"width":1440,"height":1000})
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto("http://127.0.0.1:5050/",wait_until="networkidle")
            page.get_by_role("button",name="Sign in",exact=True).click()
            page.locator('input[name="email"]').fill("helper@example.test")
            page.locator('input[name="password"]').fill("LocalDemoOnly!123")
            page.locator("dialog").get_by_role("button",name="Sign in",exact=True).click()
            page.get_by_role("heading",name="Books for a neighborhood reading corner").wait_for()
            assert page.get_by_role("button",name="Offer help").count()==4
            page.get_by_role("button",name="Offer help").first.click()
            page.get_by_role("button",name="My activity").click()
            page.get_by_role("button",name="Messages").wait_for()
            page.get_by_role("button",name="Messages").click()
            page.locator('textarea[name="message"]').fill("Browser test: coordinate a safe next step.")
            page.get_by_role("button",name="Send message").click()
            page.get_by_text("Browser test: coordinate a safe next step.",exact=True).wait_for()
            page.get_by_role("button",name="Close").click()
            page.set_viewport_size({"width":390,"height":844})
            page.get_by_role("button",name="Explore",exact=True).click()
            page.get_by_role("heading",name="Find a way to help").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors,errors
            print("Browser smoke passed: login, board, claim, activity, private message, mobile layout.")
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
