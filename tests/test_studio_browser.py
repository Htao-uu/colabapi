"""Optional real Chromium rendering check. Install playwright and a Chromium browser.
Run COLABAPI_TEST_BROWSER=/path/to/chromium python tests/test_studio_browser.py.
Screenshots only when COLABAPI_SCREENSHOTS points at an output directory."""
import os
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright, expect
from colabapi.studio import Controller, Server
from colabapi import i18n

def main():
    i18n.set_language("zh-CN", persist=False)
    controller=Controller(demo=True)
    server=Server(controller)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    dest=os.getenv("COLABAPI_SCREENSHOTS")
    def capture(page, name):
        if dest:
            folder=Path(dest);folder.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(folder/name),full_page=True)
    try:
        with sync_playwright() as p:
            args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu"]
            opts={"headless":True,"args":args}
            if os.getenv("COLABAPI_TEST_BROWSER"):opts["executable_path"]=os.environ["COLABAPI_TEST_BROWSER"]
            browser=p.chromium.launch(**opts)
            page=browser.new_page(viewport={"width":1440,"height":900}, device_scale_factor=1)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(server.url)
            expect(page.get_by_text("studio-l4",exact=True).first).to_be_visible()
            expect(page.locator("[data-metric=cpu] .metric-number")).to_have_text("17.8")
            expect(page.locator("[data-metric=gpu] .metric-number")).to_have_text("68.0")
            expect(page.locator("#demo-badge")).to_be_visible()
            expect(page.locator(".xterm-screen")).to_be_visible()
            capture(page,"studio-light-zh.png")
            page.locator("#theme").click()
            expect(page.locator("html")).to_have_attribute("data-theme","dark")
            capture(page,"studio-dark-zh.png")
            page.locator("#locale-label").click()
            page.get_by_role("button",name="English",exact=True).click()
            expect(page.get_by_text("Resource overview",exact=True)).to_be_visible()
            capture(page,"studio-dark-en.png")
            page.get_by_text("research-cpu",exact=True).first.click()
            expect(page.locator("[data-metric=gpu] .metric-number")).to_have_text("—")
            expect(page.get_by_role("button",name="New runtime")).to_be_disabled()
            page.locator("#theme").click()
            expect(page.locator("html")).to_have_attribute("data-theme","light")
            capture(page,"studio-light-en.png")
            assert not errors, errors
            print("PASS: real Chromium rendering, xterm display, dark/light, language switch, instance selection, demo allocation disabled")
            browser.close()
    finally:
        controller.close();server.shutdown();server.server_close()
if __name__=="__main__":main()
