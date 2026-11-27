"""Browser end-to-end check of the dashboard against a fresh, empty server.

    evalforge serve --no-auth &            # empty EVALFORGE_HOME
    pip install playwright && playwright install chromium   # or set CHROME_PATH
    python scripts/e2e_browser.py

Creates a project, a mock provider and model, a dataset, runs an evaluation through the
UI and checks the verdict strip. Exits non-zero on failure.
"""

import asyncio
import json
import os

from playwright.async_api import async_playwright, expect

BASE = os.environ.get("EVALFORGE_URL", "http://127.0.0.1:8000")

DATA = "\n".join(
    json.dumps(c)
    for c in [
        {"id": "fr", "input": {"prompt": "Capital of France?"}, "expected_output": "Paris"},
        {"id": "es", "input": {"prompt": "Capital of Spain?"}, "expected_output": "Madrid"},
    ]
)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH") or None, args=["--no-sandbox"]
        )
        page = await b.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(f"{BASE}/projects")
        steps = []
        # 1. create project
        await page.get_by_role("button", name="Create project").first.click()
        await page.get_by_label("Name").fill("E2E Project")
        await page.get_by_role("dialog").get_by_role("button", name="Create project").click()
        await expect(page.get_by_text("Provider connections")).to_be_visible(timeout=10000)
        steps.append("project created")
        # 2. provider
        await page.get_by_role("button", name="Add provider").click()
        d = page.get_by_role("dialog")
        await d.get_by_label("Name").fill("mock")
        rules = {"rules": [{"match": "france", "response": "Paris"}], "default": "unknown"}
        await d.get_by_label("Options (JSON)").fill(json.dumps(rules))
        await d.get_by_role("button", name="Save provider").click()
        await expect(page.get_by_role("cell", name="mock").first).to_be_visible(timeout=10000)
        steps.append("provider added")
        # 3. model
        await page.get_by_role("button", name="Add configuration").click()
        d = page.get_by_role("dialog")
        await d.get_by_label("Configuration name").fill("baseline")
        await d.get_by_label("Model id").fill("mock-1")
        await d.get_by_role("button", name="Save configuration").click()
        await expect(page.get_by_role("cell", name="baseline")).to_be_visible(timeout=10000)
        steps.append("model added")
        # 4. dataset
        await page.get_by_role("link", name="Datasets").first.click()
        await page.get_by_role("button", name="Create dataset").first.click()
        d = page.get_by_role("dialog")
        await d.get_by_label("Name").fill("capitals")
        await d.get_by_label("Dataset content").fill(DATA)
        await d.get_by_role("button", name="Create dataset").click()
        await expect(page.get_by_role("heading", name="capitals")).to_be_visible(timeout=10000)
        steps.append("dataset created")
        # 5. run evaluation
        await page.get_by_role("link", name="Experiments").first.click()
        await page.get_by_role("button", name="Run evaluation").first.click()
        d = page.get_by_role("dialog")
        await d.get_by_label("exact_match").check()
        await d.get_by_role("button", name="Start evaluation").click()
        await expect(page.get_by_text("completed").first).to_be_visible(timeout=20000)
        steps.append("evaluation completed")
        strip = page.locator("[role=img][aria-label*='cases']").first
        txt = await strip.get_attribute("aria-label")
        assert txt and "2 cases, 1 failed, 1 passed" in txt, txt
        steps.append(f"verdict strip: {txt}")
        assert not errors, errors
        shot = os.environ.get("E2E_SCREENSHOT", "e2e-final.png")
        await page.screenshot(path=shot, full_page=True)
        print(json.dumps({"steps": steps, "page_errors": errors}, indent=1))
        await b.close()


asyncio.run(main())
