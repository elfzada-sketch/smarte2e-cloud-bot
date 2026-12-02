import json
import os
import sys
from datetime import datetime, timezone
from typing import List, Set

import gspread
from google.oauth2.service_account import Credentials

from scraper import SmartE2EScraper

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def get_env_required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        print(f"[ERROR] Missing required environment variable: {name}", file=sys.stderr)
        sys.exit(1)
    return value


def connect_sheet(creds_json_str: str, sheet_id: str, worksheet_name: str):
    creds_dict = json.loads(creds_json_str)
    credentials = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(credentials)
    spreadsheet = client.open_by_key(sheet_id)
    try:
        return spreadsheet.worksheet(worksheet_name)
    except gspread.WorksheetNotFound:
        return spreadsheet.add_worksheet(title=worksheet_name, rows=1000, cols=20)


def append_deduplicated_rows(worksheet, new_rows: List[List[str]]) -> int:
    """เพิ่มเฉพาะแถวที่ยังไม่เคยมีในชีต เพื่อป้องกันข้อมูลซ้ำและประหยัดโควตา API"""
    if not new_rows:
        return 0

    existing_values = worksheet.get_all_values()
    seen_keys: Set[str] = set()

    for row in existing_values[1:]:  # ข้ามแถวหัวตาราง
        if row:
            key = "||".join(row[:2]) if len(row) >= 2 else "||".join(row)
            seen_keys.add(key)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    rows_to_append: List[List[str]] = []

    for r in new_rows:
        key = "||".join(r[:2]) if len(r) >= 2 else "||".join(r)
        if key and key not in seen_keys:
            seen_keys.add(key)
            # แนบเวลาที่ดึงข้อมูลไว้คอลัมน์ท้ายสุด
            rows_to_append.append(r + [timestamp])

    if not existing_values:
        header = ["col_1", "col_2", "col_3", "synced_at_utc"]
        worksheet.append_row(header, value_input_option="USER_ENTERED")

    if rows_to_append:
        # ใช้ USER_ENTERED เพื่อให้ค่าตัวเลข/ข้อความพร้อมนำไปคัดลอกหรือวิเคราะห์ต่อได้สะดวก
        worksheet.append_rows(rows_to_append, value_input_option="USER_ENTERED")

    return len(rows_to_append)


def main() -> None:
    base_url = get_env_required("E2E_BASE_URL")
    username = get_env_required("E2E_USER")
    password = get_env_required("E2E_PASS")
    creds_json = get_env_required("GOOGLE_CREDENTIALS")
    sheet_id = get_env_required("SHEET_ID")

    worksheet_name = os.environ.get("SHEET_TAB", "SmartE2E_Data").strip() or "SmartE2E_Data"
    shard_index = int(os.environ.get("SHARD_INDEX", "0"))
    shard_total = int(os.environ.get("SHARD_TOTAL", "1"))

    scraper = SmartE2EScraper(
        base_url=base_url,
        username=username,
        password=password,
        shard_index=shard_index,
        shard_total=shard_total,
        headless=True,
    )
    rows = scraper.run_dual_scan()
    worksheet = connect_sheet(creds_json, sheet_id, worksheet_name)
    added_count = append_deduplicated_rows(worksheet, rows)

    print(
        f"[DONE] shard={shard_index + 1}/{shard_total} | fetched={len(rows)} | appended={added_count}"
    )


if __name__ == "__main__":
    main()