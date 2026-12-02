import time
from typing import Dict, List

from playwright.sync_api import Page, sync_playwright


class SmartE2EScraper:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        login_path: str = "",
        tasks_path: str = "",
        shard_index: int = 0,
        shard_total: int = 1,
        headless: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.login_path = login_path
        self.tasks_path = tasks_path
        self.shard_index = shard_index
        self.shard_total = shard_total
        self.headless = headless

    def _build_url(self, path: str) -> str:
        if not path:
            return self.base_url
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if not path.startswith("/"):
            path = "/" + path
        return f"{self.base_url}{path}"

    def login(self, page: Page) -> None:
        target_url = self._build_url(self.login_path)
        print(f"[DEBUG] Navigating to: {target_url}")
        page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3000)
        print(f"[DEBUG] Current URL: {page.url} | Title: {page.title()}")

        user_input = page.locator(
            'form#formLogin input[name="username"], input[name="username"]'
        ).first
        pass_input = page.locator(
            'form#formLogin input[name="password"], input[name="password"]'
        ).first
        login_btn = page.locator(
            'form#formLogin button:has-text("HR Login"), button:has-text("HR Login"), form#formLogin button[type="submit"]'
        ).first

        try:
            user_input.wait_for(state="visible", timeout=20000)
        except Exception as exc:
            body_text = page.locator("body").inner_text().strip().replace("\n", " ")[:400]
            print(f"[DEBUG] Body text preview: {body_text}")
            raise exc

        user_input.fill(self.username)

        pass_input.wait_for(state="visible", timeout=20000)
        pass_input.fill(self.password)

        login_btn.click()
        page.wait_for_load_state("domcontentloaded", timeout=30000)
        time.sleep(2)

    def _extract_current_page_rows(self, page: Page) -> List[List[str]]:
        rows: List[List[str]] = []
        tr_elements = page.locator("table tbody tr")
        count = tr_elements.count()
        for i in range(count):
            cells = [c.strip() for c in tr_elements.nth(i).locator("td").all_inner_texts()]
            if any(cells):
                rows.append(cells)
        return rows

    def _fetch_top_down(self, page: Page, max_pages: int = 50) -> List[List[str]]:
        collected: List[List[str]] = []
        for _ in range(1, max_pages + 1):
            rows = self._extract_current_page_rows(page)
            if not rows:
                break
            collected.extend(rows)
            next_btn = page.locator('button[aria-label="Next page"], .pagination-next')
            if next_btn.count() == 0 or next_btn.first.is_disabled():
                break
            next_btn.first.click()
            page.wait_for_load_state("domcontentloaded")
            time.sleep(0.5)
        return collected

    def _fetch_bottom_up(self, page: Page, max_pages: int = 50) -> List[List[str]]:
        collected: List[List[str]] = []
        last_btn = page.locator('button[aria-label="Last page"], .pagination-last')
        if last_btn.count() > 0 and not last_btn.first.is_disabled():
            last_btn.first.click()
            page.wait_for_load_state("domcontentloaded")
            time.sleep(0.5)

        for _ in range(max_pages):
            rows = self._extract_current_page_rows(page)
            if not rows:
                break
            collected.extend(rows)
            prev_btn = page.locator('button[aria-label="Previous page"], .pagination-prev')
            if prev_btn.count() == 0 or prev_btn.first.is_disabled():
                break
            prev_btn.first.click()
            page.wait_for_load_state("domcontentloaded")
            time.sleep(0.5)
        return collected

    def run_dual_scan(self) -> List[List[str]]:
        merged: Dict[str, List[str]] = {}

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.headless)
            context = browser.new_context(viewport={"width": 1366, "height": 768})
            page = context.new_page()

            try:
                self.login(page)
                if self.tasks_path:
                    page.goto(
                        self._build_url(self.tasks_path),
                        wait_until="domcontentloaded",
                        timeout=45000,
                    )
                    time.sleep(2)

                top_rows = self._fetch_top_down(page)
                bottom_rows = self._fetch_bottom_up(page)

                for r in top_rows + bottom_rows:
                    key = "||".join(r[:2]) if len(r) >= 2 else "||".join(r)
                    if key and key not in merged:
                        merged[key] = r
            finally:
                browser.close()

        unique_rows = list(merged.values())

        if self.shard_total > 1:
            return [
                row
                for idx, row in enumerate(unique_rows)
                if (idx % self.shard_total) == self.shard_index
            ]

        return unique_rows
