"""Open an offline Chromium page for local SVG operations."""

import base64
import shutil
from contextlib import contextmanager
from pathlib import Path


def data_uri(path):
    content = base64.b64encode(path.read_bytes()).decode("ascii")
    return "data:image/svg+xml;base64," + content


@contextmanager
def offline_page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as driver:
        try:
            bundled = Path(driver.chromium.executable_path).is_file()
        except PermissionError:
            bundled = False
        options = {}
        if not bundled:
            for name in ("chromium", "chromium-browser", "google-chrome"):
                executable = shutil.which(name)
                if executable:
                    options["executable_path"] = executable
                    break
            else:
                options["channel"] = "chrome"
        browser = driver.chromium.launch(headless=True, **options)
        try:
            page = browser.new_page(java_script_enabled=False)
            page.route("**/*", lambda request: request.abort())
            yield page
        finally:
            browser.close()
