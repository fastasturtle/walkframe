"""Exercise a file URL while separate commands append and close its feed."""

import sys
import tempfile
from pathlib import Path

import numpy as np
from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walkframe.preview import finish, post, start
from walkframe.publish import browser


def test_preview(root):
    run = root / "run with spaces"
    live = start(run, "Sample", root / "preview.html")
    img = np.full((200, 340, 3), [40, 50, 180], np.uint8)
    archive = root / "finished.html"
    with browser(live, preview=True) as page:
        expect(page.locator("#project")).to_have_text("Sample")
        assert page.locator("#hint").is_visible()
        post(run, img, "First")
        expect(page.locator("#mainImage")).to_have_js_property("naturalWidth", 340)
        post(run, 255 - img, "Second")
        expect(page.locator("#caption")).to_have_text("Second")
        page.keyboard.press("ArrowLeft")
        page.locator("#plus").click()
        post(run, img, "Third")
        expect(page.locator("nav button")).to_have_count(3)
        assert page.locator("#caption").inner_text() == "First"
        assert page.locator("#zoom").inner_text() == "150%"
        page.locator("#follow").click()
        assert page.locator("#caption").inner_text() == "Third"
        assert page.locator("#zoom").inner_text() == "Fit"
        page.set_viewport_size({"width": 370, "height": 740})
        page.locator("nav button").first.click()
        assert page.locator("#caption").inner_text() == "First"
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        finish(run, archive)
        expect(page.locator("#status")).to_have_text("Review complete")
        assert page.locator("#caption").inner_text() == "First"
    run.rename(root / "moved")
    with browser(archive, preview=True) as page:
        expect(page.locator("#mainImage")).to_have_js_property("naturalWidth", 340)
        page.locator("#follow").click()
        assert page.locator("#caption").inner_text() == "First"
        page.locator("#play").click()
        page.keyboard.press("ArrowRight")
        assert page.locator("#caption").inner_text() == "Second"
        assert page.evaluate(
            "performance.getEntriesByType('resource').every(e=>e.name.startsWith('data:'))"
        )
    print("Live preview and standalone replay passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        test_preview(Path(temp))
