"""Uses the sharing page like a person would, on a computer and on a phone.

  python -m http.server 8000 -d site &
  python tools/browser_check.py http://localhost:8000/share.html
  FILM=docs/media/share.webp python tools/browser_check.py http://localhost:8000/share.html
"""

import io
import os
import sys

from playwright.sync_api import sync_playwright

url = sys.argv[1]


def look(page, width):
    wrong = []
    page.on("pageerror", lambda e: wrong.append(str(e)))
    page.goto(url)
    for i in range(3):
        page.locator("[data-try]").nth(i).click()
        assert page.locator("#pills .pill").count() >= 4 and page.locator("#copy mark").count() > 3
        assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.locator("[data-try]").nth(0).click()
    copy = page.inner_text("#copy")
    assert not any(x in copy for x in ("Anna", "Mrs White", "8505", "N2762257", "Okafor")) and "White blood cells" in copy
    with page.expect_download() as d:
        page.click("#save")
    assert open(d.value.path(), encoding="utf8").read().startswith("MSH|")
    page.fill("#raw", "hello")
    assert "MSH" in page.inner_text("#warn")
    assert not wrong, wrong


def film(browser, path):
    from PIL import Image
    frames, page = [], browser.new_page(viewport={"width": 1240, "height": 820})

    def shoot(n, wait=60):
        for _ in range(n):
            frames.append(Image.open(io.BytesIO(page.screenshot(type="jpeg", quality=92))).convert("RGB").resize((940, 622)))
            page.wait_for_timeout(wait)
    page.goto(url)
    page.wait_for_timeout(500)
    shoot(12)
    page.evaluate("scrollTo(0, document.querySelector('.two').offsetTop - 20)")
    for i in (1, 2, 0):
        page.locator("[data-try]").nth(i).click()
        shoot(10)
    top = page.evaluate("document.querySelector('section').offsetTop")
    start = page.evaluate("scrollY")
    for k in range(1, 9):
        page.evaluate(f"scrollTo(0, {start + (top + 40 - start) * k / 8})")
        shoot(1)
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=[130] * (len(frames) - 1) + [2600], loop=0, quality=60, method=5)
    print(path, os.path.getsize(path) // 1024, "KB", len(frames), "frames")


with sync_playwright() as p:
    browser = p.chromium.launch()
    for width, height in ((1280, 900), (390, 844)):
        look(browser.new_page(viewport={"width": width, "height": height}), width)
        print(f"{width} wide: fine")
    if os.environ.get("FILM"):
        film(browser, os.environ["FILM"])
    browser.close()
