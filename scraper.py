import os
import time
from typing import Dict, List, Tuple

from playwright.sync_api import Page, sync_playwright


class SmartE2EScraper:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        shard_index: int = 0,
        shard_total: int = 1,
        headless: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.shard_index = shard_index
        self.shard_total = shard_total
        self.headless = headless

    def login(self, page: Page) -> None:
        page.goto(f"{self.base_url}/login", wait_until="networkidle")
        # ปรับ selector ช่องกรอกและปุ่มล็อกอินให้ตรงกับหน้าเว็บ SmartE2E จริง
        page.fill('input[name="username"]', self.username)
        page.fill('input[name="password"]', self.password)
        page.click('button[type="submit"]')
        page.wait_for_load_state("networkidle")

    def _extract_current_page_rows(self, page: Page) -> List[List[str]]:
        """ดึงแถวข้อมูลจากตารางในหน้าปัจจุบัน"""
        rows: List[List[str]] = []
        tr_elements = page.locator("table tbody tr")
        count = tr_elements.count()
        for i in range(count):
            cells = [c.strip() for c in tr_elements.nth(i).locator("td").all_inner_texts()]
            if any(cells):
                rows.append(cells)
        return rows

    def _fetch_top_down(self, page: Page, max_pages: int = 50) -> List[List[str]]:
        """กวาดข้อมูลจากหน้าแรกไล่ลงไป (บนลงล่าง)"""
        collected: List[List[str]] = []
        for page_num in range(1, max_pages + 1):
            rows = self._extract_current_page_rows(page)
            if not rows:
                break
            collected.extend(rows)
            next_btn = page.locator('button[aria-label="Next page"], .pagination-next')
            if next_btn.count() == 0 or next_btn.first.is_disabled():
                break
            next_btn.first.click()
            page.wait_for_load_state("networkidle")
            time.sleep(0.5)
        return collected

    def _fetch_bottom_up(self, page: Page, max_pages: int = 50) -> List[List[str]]:
        """กวาดข้อมูลย้อนจากหน้าท้ายขึ้นมา (ล่างขึ้นบน)"""
        collected: List[List[str]] = []
        last_btn = page.locator('button[aria-label="Last page"], .pagination-last')
        if last_btn.count() > 0 and not last_btn.first.is_disabled():
            last_btn.first.click()
            page.wait_for_load_state("networkidle")

        for _ in range(max_pages):
            rows = self._extract_current_page_rows(page)
            if not rows:
                break
            collected.extend(rows)
            prev_btn = page.locator('button[aria-label="Previous page"], .pagination-prev')
            if prev_btn.count() == 0 or prev_btn.first.is_disabled():
                break
            prev_btn.first.click()
            page.wait_for_load_state("networkidle")
            time.sleep(0.5)
        return collected

    def run_dual_scan(self) -> List[List[str]]:
        """รันการดึงข้อมูลสองทางแล้วรวม + กรองตาม Matrix Shard"""
        merged: Dict[str, List[str]] = {}

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.headless)
            context = browser.new_context()
            page = context.new_page()

            try:
                self.login(page)
                # ไปยังหน้าตารางงานเป้าหมายของ SmartE2E
                page.goto(f"{self.base_url}/tasks", wait_until="networkidle")

                top_rows = self._fetch_top_down(page)
                bottom_rows = self._fetch_bottom_up(page)

                for r in top_rows + bottom_rows:
                    # ใช้คอลัมน์แรกเป็นคีย์หลัก (ปรับ index ตามโครงสร้างจริง)
                    key = "||".join(r[:2]) if len(r) >= 2 else "||".join(r)
                    if key and key not in merged:
                        merged[key] = r
            finally:
                browser.close()

        unique_rows = list(merged.values())

        # แบ่งงานตาม Matrix Shard เพื่อลดภาระและป้องกันชนกันเมื่อรันหลายเครื่อง
        if self.shard_total > 1:
            sharded_rows = [
                row
                for idx, row in enumerate(unique_rows)
                if (idx % self.shard_total) == self.shard_index
            ]
            return sharded_rows

        return unique_rows