"""Exercise a file URL while separate commands append and close its feed."""

import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walkframe.preview import finish, post, start
from walkframe.publish import ROOT, browser, build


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
        post(run, img, "Third")
        expect(page.locator("nav button")).to_have_count(3)
        expect(page.locator("#caption")).to_have_text("Second", timeout=6000)
        page.keyboard.press("ArrowLeft")
        page.locator("#plus").click()
        page.wait_for_timeout(2550)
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


def test_overlay(root):
    run = root / "room"
    live = start(run, "Overlay")
    img = np.full((160, 220, 3), [80, 144, 72], np.uint8)
    post(run, img, "First")
    shutil.copyfile(ROOT / "examples/gallery.json", run / "scene.json")
    tour = run / "delivery/tour.html"
    with browser(live, preview=True) as page:
        expect(page.locator("#tourLink")).not_to_be_visible()
        build(run, html_only=True)
        expect(page.locator("#tourLink")).to_be_visible()
        page.locator("#tourLink").click()
        expect(page.locator("#timelineOpen")).to_be_visible()
        page.evaluate("async()=>await window.ready")
        before = page.evaluate("walkframe.view()")
        page.locator("#timelineOpen").click()
        frame = page.frame_locator("#timelineFrame")
        expect(frame.locator("#caption")).to_have_text("First")
        expect(frame.locator("#mainImage")).to_have_js_property("naturalWidth", 220)
        expect(frame.locator("#tourLink")).not_to_be_visible()
        post(run, 255 - img, "Second")
        expect(frame.locator("#caption")).to_have_text("Second")
        frame.locator("#prev").click()
        frame.locator("#plus").click()
        page.keyboard.down("w")
        page.wait_for_timeout(270)
        page.keyboard.up("w")
        page.keyboard.press("Escape")
        expect(page.locator("#timeline")).not_to_be_visible()
        assert page.evaluate("walkframe.view()") == before
        page.keyboard.press("h")
        expect(frame.locator("#zoom")).to_have_text("150%")
        expect(frame.locator("#caption")).to_have_text("First")
        page.locator("#timelineExit").click()
        finish(run, live)
    # A standalone tour must survive removal of every companion file.
    standalone = root / "standalone.html"
    shutil.copyfile(tour, standalone)
    build(run, private=True, html_only=True)
    assert "timelineSource" not in tour.read_text()
    assert "timelineSource" in standalone.read_text()
    run.rename(root / "hidden")
    with browser(standalone) as page:
        page.locator("#timelineOpen").click()
        frame = page.frame_locator("#timelineFrame")
        expect(frame.locator("#caption")).to_have_text("Second")
        expect(frame.locator("#mainImage")).to_have_js_property("naturalWidth", 220)
    print("Live and archived history in the main walkthrough passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        test_preview(Path(temp))
        test_overlay(Path(temp))
