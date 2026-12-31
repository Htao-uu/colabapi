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
            if os.getenv("COLABAPI_TEST_SINGLE_PROCESS"):args+=["--single-process","--no-zygote"]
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
            # Page stays fixed at the supported minimum size and desktop sizes.
            controller.rows_data=lambda: [
                {"name":f"session-{i}", "runtime":"cpu", "status":"active", "remaining":"10h"}
                for i in range(7)
            ]
            expect(page.get_by_text("session-0",exact=True).first).to_be_visible()
            expect(page.locator("#session-pagination")).to_be_visible()
            for width,height in [(900,640),(1024,700),(1250,850),(1440,900)]:
                page.set_viewport_size({"width":width,"height":height})
                page.wait_for_timeout(200)
                bounds=page.evaluate("""() => ({
                  page:document.documentElement.scrollHeight,
                  width:document.documentElement.scrollWidth,
                  layout:[...document.querySelectorAll('header, .metric, .studio-workspace, .studio-sidebar-footer, .terminal-wrap footer, #session-pagination, .toolbar')].map(e=>({class:e.className,bottom:e.getBoundingClientRect().bottom,right:e.getBoundingClientRect().right})),
                  aside:document.querySelector('.studio-sidebar').scrollHeight,
                  asideClient:document.querySelector('.studio-sidebar').clientHeight,
                  pageY:scrollY
                })""")
                assert bounds["page"]<=height and bounds["width"]<=width, bounds
                assert bounds["aside"]<=bounds["asideClient"]+1, bounds
                assert all(e["bottom"]<=height+1 and e["right"]<=width+1 for e in bounds["layout"]), bounds
                if (width,height)==(900,640):capture(page,"studio-compact-pagination.png")
                page.mouse.wheel(0,700)
                assert page.evaluate("scrollY") == 0, bounds
            page.locator("#sessions-next").click()
            expect(page.locator("#session-page")).to_have_text("2 / 4")
            expect(page.get_by_text("session-2",exact=True)).to_be_visible()
            page.locator("#sessions-next").click()
            expect(page.get_by_text("session-4",exact=True)).to_be_visible()
            page.locator("#sessions-next").click()
            expect(page.get_by_text("session-6",exact=True)).to_be_visible()
            expect(page.locator("#sessions-next")).to_be_disabled()
            page.locator("#sessions-prev").click()
            expect(page.get_by_text("session-4",exact=True)).to_be_visible()
            assert not errors, errors
            print("PASS: real Chromium rendering, xterm display, dark/light, language switch, instance selection, demo allocation disabled")
            browser.close()
    finally:
        controller.close();server.shutdown();server.server_close()
if __name__=="__main__":main()
