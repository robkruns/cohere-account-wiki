"""Headless Chromium Playwright tests for Proposal / Demo split and SVG bounds."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path
from typing import Dict, List

import pytest
import uvicorn

playwright_sync = pytest.importorskip("playwright.sync_api")
sync_playwright = playwright_sync.sync_playwright

from app.main import app  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SCREENSHOT_DIR = REPO_ROOT / "docs" / "screenshots"

PROPOSAL_SECTION_IDS = [
    "problem",
    "scope",
    "concept",
    "hybrid-support",
    "how-it-runs",
    "what-it-improves",
    "see-it-working",
]
CUSTOMERS = ["aldervane", "northgate", "halberd"]
DEMO_TABS = ["ask", "wiki", "brief", "digest", "console", "bundle", "tiers", "mcp"]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live_server_url() -> str:
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.1)
    else:
        raise RuntimeError("Uvicorn test server failed to start")

    yield f"http://127.0.0.1:{port}"

    server.should_exit = True
    thread.join(timeout=5)


def _assert_svg_bounds(page, diagram_name: str) -> None:
    """Assert every tagged <text> sits inside its paired <rect> and inside viewBox."""
    results: Dict = page.evaluate(
        """(name) => {
          const svg = document.querySelector(`svg[data-diagram="${name}"]`);
          if (!svg) return { error: `SVG data-diagram="${name}" not found` };
          const vb = svg.viewBox.baseVal;
          const svgRect = svg.getBoundingClientRect();
          const scale = vb.width > 0 ? svgRect.width / vb.width : 1;

          const boxes = {};
          svg.querySelectorAll("rect[data-box]").forEach((r) => {
            const b = r.getBBox();
            boxes[r.getAttribute("data-box")] = {
              x: b.x, y: b.y, width: b.width, height: b.height
            };
          });

          const failures = [];
          let checked = 0;
          svg.querySelectorAll("text").forEach((t) => {
            const target = t.getAttribute("data-label-for");
            const txt = (t.textContent || "").trim().replace(/\\s+/g, " ");
            if (!target) {
              failures.push(`Untagged <text>: "${txt}"`);
              return;
            }
            const rect = boxes[target];
            if (!rect) {
              failures.push(`Missing data-box="${target}" for text "${txt}"`);
              return;
            }
            const tb = t.getBBox();
            checked += 1;
            const tol = 1.5;
            if (
              tb.x < rect.x - tol ||
              tb.x + tb.width > rect.x + rect.width + tol ||
              tb.y < rect.y - tol ||
              tb.y + tb.height > rect.y + rect.height + tol
            ) {
              failures.push(
                `Text "${txt}" bbox (${tb.x.toFixed(1)},${tb.y.toFixed(1)},${tb.width.toFixed(1)}x${tb.height.toFixed(1)}) ` +
                `overflows box "${target}" (${rect.x.toFixed(1)},${rect.y.toFixed(1)},${rect.width.toFixed(1)}x${rect.height.toFixed(1)})`
              );
            }
            if (
              tb.x < vb.x - tol ||
              tb.x + tb.width > vb.x + vb.width + tol ||
              tb.y < vb.y - tol ||
              tb.y + tb.height > vb.y + vb.height + tol
            ) {
              failures.push(
                `Text "${txt}" bbox overflows SVG viewBox (${vb.width}x${vb.height})`
              );
            }
            const fs = parseFloat(t.getAttribute("font-size") || "12");
            const renderedFs = fs * scale;
            if (renderedFs < 11.0) {
              failures.push(
                `Text "${txt}" rendered font-size ${renderedFs.toFixed(1)}px < 11px (svg font-size=${fs}, scale=${scale.toFixed(2)})`
              );
            }
          });
          return { checked, failures, boxCount: Object.keys(boxes).length };
        }""",
        diagram_name,
    )
    assert "error" not in results, results.get("error")
    assert results["checked"] > 0, f"No text elements checked in {diagram_name}"
    assert not results["failures"], f"SVG overflow/sizing issues in {diagram_name}:\n" + "\n".join(results["failures"])


def test_proposal_demo_split_and_svg_bounds(live_server_url: str) -> None:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        console_errors: List[str] = []
        page.on("pageerror", lambda err: console_errors.append(str(err)))

        # 1. Load / and assert Proposal is the default with no customer data visible
        page.goto(live_server_url, wait_until="networkidle")
        page.wait_for_selector(".proposal-layout")

        assert "active" in (page.locator("#modeBtnProposal").get_attribute("class") or "")
        assert not page.locator("#demoControlsBar").is_visible()
        assert page.locator(".aw-kpi-row").count() == 0
        assert page.locator(".aw-subnav").count() == 0

        body_text = page.locator("body").inner_text()
        assert "30/60/90" not in body_text
        assert "Contract ARR" not in body_text

        # Visit every Proposal section via sticky TOC
        for sec_id in PROPOSAL_SECTION_IDS:
            link = page.locator(f'.proposal-toc a[href="#proposal/{sec_id}"]')
            assert link.is_visible(), f"Missing TOC link for {sec_id}"
            link.click()
            page.wait_for_selector(f"#proposal-sec-{sec_id}")
            assert page.evaluate("window.location.hash") == f"#proposal/{sec_id}"

        # Full-page Proposal screenshot
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=str(SCREENSHOT_DIR / "proposal-full.png"), full_page=True)

        # 2. Verify Operating Loop SVG bounds & screenshot
        _assert_svg_bounds(page, "operating-loop")
        page.locator('svg[data-diagram="operating-loop"]').screenshot(
            path=str(SCREENSHOT_DIR / "diagram-operating-loop.png")
        )

        # 3. Verify Hybrid Platform SVG bounds across all 4 Simulate Flow states
        sim_states = [
            ("generic", "Generic"),
            ("connected", "Connected tier example"),
            ("sovereign", "Sovereign tier example"),
            ("air_gapped", "Air-gapped tier example"),
        ]
        for state_key, btn_label in sim_states:
            page.locator("#proposal-sec-hybrid-support button", has_text=btn_label).first.click()
            page.wait_for_timeout(150)
            _assert_svg_bounds(page, "hybrid-platform")
            page.locator('svg[data-diagram="hybrid-platform"]').screenshot(
                path=str(SCREENSHOT_DIR / f"diagram-hybrid-{state_key}.png")
            )

        # 4. Click "See it working" CTA -> enters Demo Environment on Aldervane Ask tab
        page.locator("#proposal-sec-see-it-working button.primary").click()
        page.wait_for_selector(".aw-hero")
        page.wait_for_selector(".aw-subnav")

        assert "active" in (page.locator("#modeBtnDemo").get_attribute("class") or "")
        assert page.locator("#demoControlsBar").is_visible()
        assert page.evaluate("window.location.hash") == "#demo/aldervane/ask"

        # Refresh keeps Demo mode & hash
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".aw-hero")
        assert page.evaluate("window.location.hash") == "#demo/aldervane/ask"
        assert page.locator(".aw-subnav button").count() == 8
        assert "Architecture" not in page.locator(".aw-subnav").inner_text()

        # 5. Visit every Demo tab for all three customers
        for cust in CUSTOMERS:
            page.goto(f"{live_server_url}/#demo/{cust}/ask", wait_until="networkidle")
            page.wait_for_selector(".aw-hero")

            for tab in DEMO_TABS:
                page.locator(f'.aw-subnav button[data-tab="{tab}"]').click()
                page.wait_for_timeout(200)
                assert page.evaluate("window.location.hash") == f"#demo/{cust}/{tab}"

                if tab == "tiers":
                    assert page.locator('svg[data-diagram="hybrid-platform"]').count() == 0
                    assert page.locator(".mermaid").count() == 0
                elif tab == "mcp":
                    assert page.locator('svg[data-diagram="operating-loop"]').count() == 0
                    assert page.locator(".mermaid").count() == 0
                elif tab == "wiki":
                    # Click Deployment & Architecture section to verify customer product diagram
                    page.locator(".aw-wiki-sidebar button", has_text="Deployment").click()
                    page.wait_for_timeout(250)
                    assert page.locator(".mermaid").count() >= 1
                    if cust == "aldervane":
                        page.screenshot(
                            path=str(SCREENSHOT_DIR / "demo-aldervane-product-arch.png"),
                            full_page=True,
                        )

                if cust == "aldervane":
                    page.screenshot(
                        path=str(SCREENSHOT_DIR / f"demo-aldervane-{tab}.png"),
                        full_page=True,
                    )

        assert not console_errors, f"Unhandled page errors: {console_errors}"
        browser.close()
