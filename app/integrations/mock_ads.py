"""Mock ad-performance loader reading data/mock_ads.csv."""
import csv
from datetime import date
from pathlib import Path

# The integration depends on the agent's schema (not the reverse); import submodules only.
from app.agents.campaign_analyst.metrics import filter_rows
from app.agents.campaign_analyst.schemas import AdPerformanceRow

CSV_PATH = Path(__file__).resolve().parents[2] / "data" / "mock_ads.csv"


def load_ad_performance(
    platform: str | None = None, date_from: date | None = None, date_to: date | None = None,
) -> list[AdPerformanceRow]:
    # MOCK: replaced by the Meta Marketing API (GET /act_{ad_account_id}/insights, level=ad,
    # time_increment=1) and the TikTok Business API (GET /report/integrated/get/), joined with
    # the shop's order data (orders / confirmed / delivered / revenue come from the order system,
    # not from the ad platforms). Both must return AdPerformanceRow objects.
    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        rows = [AdPerformanceRow(**rec) for rec in csv.DictReader(f)]
    return filter_rows(rows, platform, date_from, date_to)
