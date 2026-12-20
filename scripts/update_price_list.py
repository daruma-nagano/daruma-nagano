#!/usr/bin/env python3
"""Update price-list-data.js from the public Google Sheets workbook.

Existing products:
  stock, price and updateDate are updated for BOX variants where condition is
  either "✨ Shrink" or "👍 No Shrink". CASE and other variants are preserved.

Name matching / new products:
  ENboxname is used to canonicalize Japanese/English product names before
  matching. Known English aliases are also normalized. Alias duplicates already
  present in the JS are merged. Only truly new canonical products are added.

Images:
  Existing and newly added products are matched by category + item name against
  data/image-url-map.json. A mapped image URL replaces the current image value.
  If no mapping exists, the current image is preserved; new products remain empty.

Non-target variants and all other fields are preserved.
Before writing, products are stably sorted by the updateDate of the
BOX / ✨ Shrink variant, newest first. Products without a target updateDate
are placed last.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import os
import re
import sys
import tempfile
import urllib.request
import unicodedata
from collections import Counter, OrderedDict
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

SHEET_ID = "1IXVH9SGgtwnFd3ni_Rg-scFaNEk7xQJMnvvj7Mdc4rQ"
EXPORT_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx"
TARGET_TYPE = "BOX"
TARGET_CONDITION = "✨ Shrink"
TARGET_CONDITIONS = {"✨ Shrink", "👍 No Shrink"}

# Operational validation thresholds. Environment variables can override these
# without changing source code.
MAX_SHEET_AGE_DAYS = int(os.getenv("MAX_SHEET_AGE_DAYS", "2"))
MAX_BOX_PRICE_JPY = int(os.getenv("MAX_BOX_PRICE_JPY", "2000000"))
MAX_PRICE_CHANGE_RATIO = float(os.getenv("MAX_PRICE_CHANGE_RATIO", "0.50"))
JST = ZoneInfo("Asia/Tokyo")

SECTIONS = {
    "Pokémon": {"item": 2, "type": 4, "condition": 5, "stock": 6, "price": 7, "date": 8},
    "One Piece": {"item": 10, "type": 12, "condition": 13, "stock": 14, "price": 15, "date": 16},
}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--js", default="en/price-list/price-list-data.js")
    p.add_argument("--xlsx", help="Use a local workbook instead of downloading the public sheet")
    p.add_argument("--report", default="price-list-update-report.csv")
    p.add_argument("--image-map", default="data/image-url-map.json")
    p.add_argument(
        "--release-map",
        default="data/release-dates.json",
        help="発売日の対応表。無ければ発売日は付与せず、従来の並び順のままにする。",
    )
    p.add_argument(
        "--prune-missing",
        action="store_true",
        help="シートに存在しなくなった商品をJSから削除する。既定は削除せず検証エラーにする。",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="検証とレポート出力だけ行い、JSファイルは書き換えない。",
    )
    return p.parse_args()


def download_xlsx() -> Path:
    request = urllib.request.Request(
        EXPORT_URL,
        headers={"User-Agent": "Mozilla/5.0 GitHub-Actions-Price-Updater/2.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            content_type = response.headers.get("Content-Type", "")
            data = response.read()
    except Exception as exc:
        raise RuntimeError(f"Google Sheet download failed: {exc}") from exc

    if len(data) < 1000 or data[:2] != b"PK":
        raise RuntimeError(
            f"Downloaded content is not an XLSX file: content-type={content_type!r}, bytes={len(data)}"
        )

    tmp = tempfile.NamedTemporaryFile(prefix="price-list-", suffix=".xlsx", delete=False)
    tmp.write(data)
    tmp.close()
    return Path(tmp.name)


def load_js(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    match = re.fullmatch(
        r"\s*window\.DARUMA_PRICE_GROUPS\s*=\s*(\[.*\])\s*;\s*",
        text,
        flags=re.S,
    )
    if not match:
        raise RuntimeError(f"Could not parse JavaScript data: {path}")
    return json.loads(match.group(1))


def normalize_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def normalize_date(value: Any) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    raise RuntimeError(f"Unsupported update date value: {value!r}")


def normalize_name(value: Any) -> str:
    """Normalize names for alias matching without changing display spelling."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return "".join(ch for ch in text.casefold() if ch.isalnum())


# Known naming variations seen between PRICE_LIST and the website.
# Keys are raw aliases; values are canonical website names.
MANUAL_ALIASES = {
    # サイト間で表記を統一（正: Nexus Trading 側の表記）
    'Terastal Festival ex': 'Terastal Fest ex',
    'Terastal Fest ex': 'Terastal Fest ex',
    'Peerless Fighters': 'Matchless Fighters',
    'Matchless Fighters': 'Matchless Fighters',
    'Munikis Zero': 'Nihil Zero',
    'Nihil Zero': 'Nihil Zero',
    'Full Metal Wall': 'Full Metal Force',
    'Full Metal Force': 'Full Metal Force',
    'Pokemon Card 151': 'Pokémon Card 151',
    'Pokémon Card 151': 'Pokémon Card 151',
    'Pokemon GO': 'Pokémon GO',
    'Pokémon GO': 'Pokémon GO',
    # 英訳ゆれ・日本語名（ポケモン）
    'Champion Road': "Champion's Road",
    'Rebellion Crash': 'Rebel Clash',
    'Towering Perfection': 'Skyscraping Perfection',
    'Super-Burst Impact': 'Super Burst Impact',
    '拡張パック「爆熱の闘士」(XY11)': 'Fever Burst Fighter [XY11]',
    'ハイクラスパック「GXバトルブースト」(SM4+)': 'GX Battle Boost [SM4+]',
    '強化拡張パック「サン＆ムーン」(SM1+)': 'Sun & Moon Enhanced Expansion [SM1+]',
    # 型番のみの表記を正式タイトルへ（ワンピース）
    'OP-01': 'ROMANCE DAWN [OP-01]',
    'OP-02': 'Paramount War [OP-02]',
    'OP-03': 'Pillars of Strength [OP-03]',
    'OP-04': 'Kingdoms of Intrigue [OP-04]',
    'OP-05': 'Awakening of the New Era [OP-05]',
    'OP-06': 'Wings of Captain [OP-06]',
    'OP-07': '500 Years in the Future [OP-07]',
    'OP-08': 'Two Legends [OP-08]',
    'OP-09': 'Emperors in the New World [OP-09]',
    'OP-10': 'Royal Blood [OP-10]',
    'OP-11': 'A Fist of Divine Speed [OP-11]',
    'OP-12': 'Legacy of the Master [OP-12]',
    'OP-13': 'Carrying on His Will [OP-13]',
    'OP-14': 'The Azure Sea’s Seven [OP-14]',
    'OP-15': "Adventure on KAMI's Island [OP-15]",
    'OP-16': 'THE TIME OF BATTLE [OP-16]',
    'OP-17': "The World's Strongest Warriors [OP-17]",
    'EB-01': 'Memorial Collection [EB-01]',
    'EB-02': 'Anime 25th collection [EB-02]',
    'EB-03': 'ONE PIECE Heroines Edition [EB-03]',
    'EB-04': 'EGGHEAD CRISIS [EB-04]',
    'PRB-01': 'ONE PIECE CARD THE BEST [PRB-01]',
    'PRB-02': 'ONE PIECE CARD THE BEST vol.2 [PRB-02]',
    'ST-18': 'Starter Deck [ST-18]',
    'プレミアムカードコレクション - ベストセレクションvol.3-': 'Premium Card Collection — Best Selection vol.3',
    'プレミアムカードコレクション-ベストセレクション vol.2-': 'Premium Card Collection — Best Selection vol.2',
    'プレミアムカードコレクション-ベストセレクション vol.5-': 'Premium Card Collection — Best Selection vol.5',
    'プレミアムカードコレクション -6 assort vol.1-': 'Premium Card Collection — 6 Assort vol.1',
    'プレミアムカードコレクション-Leader Collection-': 'Premium Card Collection — Leader Collection',
    'ヤマト LECAFIG(レカフィグ)': 'Yamato LECAFIG figure',
    'スタートデッキ 麦わらの一味【未開封BOX】': 'Start Deck: Straw Hat Crew (sealed box)',
    '1st ANNIVERSARY SET (日本語版/ダンボール付未開封)': '1st Anniversary Set (Japanese, sealed in outer carton)',
    'ONE PIECE カードゲーム\u30002nd ANNIVERSARY SET2nd ANNIVERSARY SET(日本語版/ダンボール付未開封)': '2nd Anniversary Set (Japanese, sealed in outer carton)',
    'English 2nd ANNIVERSARY SET(日本語版/ダンボール付未開封)': '2nd Anniversary Set (English edition, sealed in outer carton)',
    'ダンボール付未開封/3rd ANNIVERSARY SET': '3rd Anniversary Set (sealed in outer carton)',
    # 従来からの別名
    'Movie Special Pack Great Detective Pikachu': 'Movie Special Pack Great Detective Pikachu',
    'ムービースペシャルパック「名探偵ピカチュウ」(SMP2)': 'Movie Special Pack Great Detective Pikachu',
    'Ultra Sun': 'Ultra Sun',
    '拡張パック「ウルトラサン」(SM5S)': 'Ultra Sun',
    'Islands Await You': 'Islands Await You',
    '拡張パック「キミを待つ島々」(SM2K)': 'Islands Await You',
    'Storm Emeralda': 'Storm Emeralda',
    '拡張パック「ストームエメラルダ」': 'Storm Emeralda',
    # 2026-12-20 追加：日本語名の行が別商品として残っていたため英語名へまとめる
    'Aura Seeker': 'Aura Seeker',
    '拡張パック「ハドウシーカー」': 'Aura Seeker',
}


def read_name_map(wb: Any) -> dict[str, str]:
    """Read Japanese -> English mappings from ENboxname and add known aliases."""
    result: dict[str, str] = {}
    if "ENboxname" in wb.sheetnames:
        ws = wb["ENboxname"]
        for row_no in range(1, ws.max_row + 1):
            jp = ws.cell(row_no, 2).value
            en = ws.cell(row_no, 3).value
            if jp not in (None, "") and en not in (None, ""):
                canonical = str(en).strip()
                result[normalize_name(jp)] = canonical
                result[normalize_name(en)] = canonical
    for alias, canonical in MANUAL_ALIASES.items():
        result[normalize_name(alias)] = canonical
        result[normalize_name(canonical)] = canonical
    return result


def canonical_item_name(item: str, name_map: dict[str, str], existing_name_map: dict[str, str]) -> str:
    key = normalize_name(item)
    if key in name_map:
        mapped = name_map[key]
        # Prefer the exact spelling already used by the site when possible.
        return existing_name_map.get(normalize_name(mapped), mapped)
    if key in existing_name_map:
        return existing_name_map[key]
    return item.strip()


def _variant_rank(variant: dict[str, Any]) -> tuple[str, int]:
    """Newest updateDate wins; same date uses the later worksheet row."""
    return (str(variant.get("updateDate") or ""), int(variant.get("_row") or 0))


def read_sheet_products(
    xlsx_path: Path,
    existing_name_map: dict[str, str],
) -> tuple[
    "OrderedDict[tuple[str, str], dict[str, Any]]",
    dict[str, str],
    list[dict[str, Any]],
    dict[str, str],
]:
    """Read products and merge Japanese/English aliases into one canonical product."""
    wb = load_workbook(xlsx_path, data_only=True, read_only=False)
    if "Price-List" not in wb.sheetnames:
        raise RuntimeError("Worksheet 'Price-List' was not found")
    ws = wb["Price-List"]
    name_map = read_name_map(wb)

    # Each canonical product keeps one winning variant per type+condition.
    # Duplicates are still collected and treated as a validation error; the
    # winning row is kept only so the diagnostic report can be completed.
    products: "OrderedDict[tuple[str, str], dict[str, Any]]" = OrderedDict()
    duplicate_variants: list[dict[str, Any]] = []

    for category, cols in SECTIONS.items():
        current_key: tuple[str, str] | None = None
        for row_no in range(6, ws.max_row + 1):
            item_cell = ws.cell(row_no, cols["item"]).value
            if item_cell not in (None, ""):
                raw_item = str(item_cell).strip()
                item = canonical_item_name(raw_item, name_map, existing_name_map)
                current_key = (category, item)
                products.setdefault(current_key, {"variant_map": OrderedDict(), "aliases": []})
                products[current_key]["aliases"].append(raw_item)

            if current_key is None:
                continue

            row_type = str(ws.cell(row_no, cols["type"]).value or "").strip()
            condition = str(ws.cell(row_no, cols["condition"]).value or "").strip()
            if not row_type or not condition:
                continue

            variant = {
                "type": row_type,
                "condition": condition,
                "stock": normalize_value(ws.cell(row_no, cols["stock"]).value),
                "price": normalize_value(ws.cell(row_no, cols["price"]).value),
                "updateDate": normalize_date(ws.cell(row_no, cols["date"]).value),
                "_row": row_no,
            }
            vkey = (row_type, condition)
            old = products[current_key]["variant_map"].get(vkey)
            if old is not None:
                duplicate_variants.append({
                    "category": current_key[0],
                    "item": current_key[1],
                    "type": row_type,
                    "condition": condition,
                    "first_row": int(old.get("_row") or 0),
                    "duplicate_row": row_no,
                    "first_stock": old.get("stock", ""),
                    "duplicate_stock": variant.get("stock", ""),
                    "first_price": old.get("price", ""),
                    "duplicate_price": variant.get("price", ""),
                    "first_update_date": old.get("updateDate", ""),
                    "duplicate_update_date": variant.get("updateDate", ""),
                })
            if old is None or _variant_rank(variant) >= _variant_rank(old):
                products[current_key]["variant_map"][vkey] = variant

    cleaned: "OrderedDict[tuple[str, str], dict[str, Any]]" = OrderedDict()
    freshness: dict[str, str] = {}
    for key, info in products.items():
        variants = []
        target_rows = []
        for raw_variant in info["variant_map"].values():
            variant = copy.deepcopy(raw_variant)
            row_no = int(variant.pop("_row"))
            variants.append(variant)
            if variant["type"] == TARGET_TYPE and variant["condition"] in TARGET_CONDITIONS:
                update_date = str(variant.get("updateDate") or "")
                if update_date and update_date > freshness.get(key[0], ""):
                    freshness[key[0]] = update_date
            if variant["type"] == TARGET_TYPE and variant["condition"] == TARGET_CONDITION:
                target_rows.append({
                    "stock": variant["stock"],
                    "price": variant["price"],
                    "updateDate": variant["updateDate"],
                    "excelRow": row_no,
                })
        if variants:
            cleaned[key] = {
                "variants": variants,
                "target_rows": target_rows,
                "aliases": list(dict.fromkeys(info["aliases"])),
            }
    return cleaned, name_map, duplicate_variants, freshness



def _coerce_number(value: Any) -> float | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("¥", "")
    if text.casefold() in {"ask", "-", ""}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def validate_duplicate_variants(duplicate_variants: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Classify duplicate input variants into fatal errors and safe warnings.

    Policy:
    - CASE / non-target variants: warning only because the Web updater does not modify them.
    - BOX target variants with identical stock/price/updateDate: warning; later row is used.
    - BOX target variants with different updateDate: warning; newest updateDate wins.
    - BOX target variants with the same updateDate but conflicting stock/price: fatal error.
      The source is ambiguous, so publishing must stop.
    """
    errors: list[str] = []
    warnings: list[str] = []

    for dup in duplicate_variants:
        label = (
            f"{dup['category']} / {dup['item']} / {dup['type']} / {dup['condition']} "
            f"rows={dup['first_row']},{dup['duplicate_row']}"
        )

        is_target = (
            dup.get("type") == TARGET_TYPE
            and dup.get("condition") in TARGET_CONDITIONS
        )
        if not is_target:
            warnings.append(f"duplicate non-target variant ignored: {label}")
            continue

        first_values = (
            normalize_value(dup.get("first_stock")),
            normalize_value(dup.get("first_price")),
            str(dup.get("first_update_date") or ""),
        )
        duplicate_values = (
            normalize_value(dup.get("duplicate_stock")),
            normalize_value(dup.get("duplicate_price")),
            str(dup.get("duplicate_update_date") or ""),
        )

        if first_values == duplicate_values:
            warnings.append(f"exact duplicate input variant collapsed: {label}")
            continue

        first_date = str(dup.get("first_update_date") or "")
        duplicate_date = str(dup.get("duplicate_update_date") or "")
        if first_date != duplicate_date:
            chosen_row = dup['duplicate_row'] if duplicate_date >= first_date else dup['first_row']
            warnings.append(
                f"stale duplicate input variant collapsed by newest updateDate: {label} "
                f"dates={first_date or '-'}->{duplicate_date or '-'} chosen_row={chosen_row}"
            )
            continue

        errors.append(
            f"conflicting duplicate input variant: {label} "
            f"same_updateDate={first_date or '-'} "
            f"values=({dup.get('first_stock')!r},{dup.get('first_price')!r})/"
            f"({dup.get('duplicate_stock')!r},{dup.get('duplicate_price')!r})"
        )

    return errors, warnings


def validate_sheet_freshness(freshness: dict[str, str]) -> list[str]:
    errors: list[str] = []
    today = datetime.now(JST).date()
    for category in ("Pokémon", "One Piece"):
        raw = freshness.get(category, "")
        if not raw:
            errors.append(f"{category}: no target updateDate was found in the input sheet")
            continue
        try:
            latest = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            errors.append(f"{category}: invalid latest updateDate: {raw!r}")
            continue
        age = (today - latest).days
        if age < 0:
            errors.append(f"{category}: latest updateDate is in the future: {raw}")
        elif age > MAX_SHEET_AGE_DAYS:
            errors.append(
                f"{category}: input sheet is stale: latest={raw}, age={age} days, "
                f"limit={MAX_SHEET_AGE_DAYS} days"
            )
    return errors


def validate_target_values(
    sheet_products: "OrderedDict[tuple[str, str], dict[str, Any]]",
    before_map: dict[tuple[str, str], dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """Return fatal errors and non-fatal warnings for BOX target variants."""
    errors: list[str] = []
    warnings: list[str] = []

    for key, info in sheet_products.items():
        target_map = {
            (str(v.get("type", "")), str(v.get("condition", ""))): v
            for v in info.get("variants", [])
            if v.get("type") == TARGET_TYPE and v.get("condition") in TARGET_CONDITIONS
        }
        for vkey, variant in target_map.items():
            stock_raw = variant.get("stock")
            price_raw = variant.get("price")
            stock_num = _coerce_number(stock_raw)
            price_num = _coerce_number(price_raw)

            # Non-empty values other than ASK/- must be numeric.
            if str(stock_raw or "").strip().casefold() not in {"", "ask", "-"} and stock_num is None:
                errors.append(f"{key} {vkey}: invalid stock value {stock_raw!r}")
            if stock_num is not None and (stock_num < 0 or not stock_num.is_integer()):
                errors.append(f"{key} {vkey}: stock must be a non-negative integer: {stock_raw!r}")

            if str(price_raw or "").strip().casefold() not in {"", "ask", "-"} and price_num is None:
                errors.append(f"{key} {vkey}: invalid price value {price_raw!r}")
            if price_num is not None and (price_num < 0 or price_num > MAX_BOX_PRICE_JPY):
                errors.append(
                    f"{key} {vkey}: price out of allowed range 0..{MAX_BOX_PRICE_JPY}: {price_raw!r}"
                )

            old_group = before_map.get(key)
            if old_group and price_num is not None:
                old_variant = next((
                    v for v in old_group.get("variants", [])
                    if str(v.get("type", "")) == vkey[0] and str(v.get("condition", "")) == vkey[1]
                ), None)
                old_price = _coerce_number(old_variant.get("price")) if old_variant else None
                if old_price and old_price > 0:
                    ratio = abs(price_num - old_price) / old_price
                    if ratio > MAX_PRICE_CHANGE_RATIO:
                        warnings.append(
                            f"{key} {vkey}: price changed {ratio:.0%}: {old_price:g} -> {price_num:g}"
                        )

        shrink = _coerce_number(target_map.get((TARGET_TYPE, "✨ Shrink"), {}).get("price"))
        no_shrink = _coerce_number(target_map.get((TARGET_TYPE, "👍 No Shrink"), {}).get("price"))
        if shrink is not None and no_shrink is not None and no_shrink > shrink:
            warnings.append(
                f"{key}: No Shrink price ({no_shrink:g}) is higher than Shrink price ({shrink:g})"
            )

    return errors, warnings

def canonicalize_existing_groups(
    groups: list[dict[str, Any]],
    name_map: dict[str, str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Remove alias duplicates already created by older workflow versions.

    Prefer the group whose item already equals the canonical name. Otherwise keep
    the first group. Variant values will subsequently be refreshed from the sheet.
    """
    existing_spelling = {
        normalize_name(str(g.get("item", ""))): str(g.get("item", ""))
        for g in groups
        if g.get("category") in ("Pokémon", "One Piece")
    }
    kept: "OrderedDict[tuple[str, str], dict[str, Any]]" = OrderedDict()
    removed: list[str] = []
    passthrough: list[dict[str, Any]] = []

    for group in groups:
        category = str(group.get("category", ""))
        if category not in ("Pokémon", "One Piece"):
            passthrough.append(group)
            continue
        raw_item = str(group.get("item", ""))
        canonical = canonical_item_name(raw_item, name_map, existing_spelling)
        key = (category, canonical)
        candidate = copy.deepcopy(group)
        candidate["item"] = canonical
        if key not in kept:
            kept[key] = candidate
            continue

        current = kept[key]
        current_is_canonical = str(current.get("item")) == canonical
        raw_is_canonical = raw_item == canonical
        if raw_is_canonical and not current_is_canonical:
            removed.append(str(current.get("item")))
            kept[key] = candidate
        else:
            removed.append(raw_item)

    result = list(kept.values())
    # Preserve non-product categories at the end exactly as before.
    result.extend(passthrough)
    return result, removed

def insert_new_group(groups: list[dict[str, Any]], group: dict[str, Any]) -> None:
    """Insert a new product at the end of its category block."""
    category = group["category"]
    last_category_index = -1
    for i, existing in enumerate(groups):
        if existing.get("category") == category:
            last_category_index = i
    if last_category_index >= 0:
        groups.insert(last_category_index + 1, group)
    else:
        groups.append(group)


def target_update_date(group: dict[str, Any]) -> str:
    """BOX / ✨ Shrink の更新日。無ければ空文字。"""
    for variant in group.get("variants", []):
        if (
            variant.get("type") == TARGET_TYPE
            and variant.get("condition") == TARGET_CONDITION
        ):
            return str(variant.get("updateDate") or "")
    return ""


def sort_groups_by_target_update_date(groups: list[dict[str, Any]]) -> None:
    """Stable-sort products by BOX / ✨ Shrink updateDate, newest first.

    Python's sort is stable, so products with the same updateDate retain
    their existing relative order. Products without a target date go last.
    """
    groups.sort(key=target_update_date, reverse=True)


def sort_groups_by_release_date(groups: list[dict[str, Any]]) -> None:
    """発売日の新しい順に並べ替える。

    2026-09-28 追加:
      従来は BOX ✨Shrink の更新日順だったため、毎日並び順が変わって
      目的の商品を探しづらかった。発売日順にすると並びが安定する。

      発売日が分からない商品（イベント配布品など）は末尾にまとめ、
      その中では従来どおり更新日の新しい順にする。
      発売日の対応表が無いときは全件が末尾扱いになるため、
      並び順は従来（更新日順）と同じになる。
    """
    def key(group: dict[str, Any]) -> tuple[int, str, str]:
        release = str(group.get("releaseDate") or "")
        return (1 if release else 0, release, target_update_date(group))

    groups.sort(key=key, reverse=True)




def prune_missing_groups(
    groups: list[dict[str, Any]],
    missing_keys: list[tuple[str, str]],
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """シートに存在しなくなった商品をJSから取り除く。

    2026-09-23 追加:
      スプレッドシート側で重複ブロックや旧表記を整理すると、
      サイト側のJSにだけ残った商品が「シートに無い」と判定され、
      検証エラーで更新が止まる。
      整理を反映したいときに、この関数で該当商品を落とす。

      呼び出し側で --prune-missing を指定したときだけ使う。
      既定では削除せず検証エラーのままにして、
      シートの破損や一時的な取得失敗でサイトの商品が消えるのを防ぐ。

    戻り値は (残す商品, 実際に削除した商品キー)。
    """
    if not missing_keys:
        return groups, []
    targets = set(missing_keys)
    kept: list[dict[str, Any]] = []
    pruned: list[tuple[str, str]] = []
    for group in groups:
        key = (str(group.get("category", "")), str(group.get("item", "")))
        if key in targets:
            pruned.append(key)
            continue
        kept.append(group)
    return kept, pruned


def load_release_map(path: Path) -> dict[tuple[str, str], str]:
    """category + item -> 発売日 の対応表を読む。ファイルが無いのは異常ではない。

    items はシンソク側のマスタから生成した分、manualItems はマスタに無い
    商品の手入力分。同じ商品が両方にあるときは manualItems を採用する。
    """
    if not path.exists():
        print(f"Release map not found; release dates skipped: {path}")
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {}
    result: dict[tuple[str, str], str] = {}
    for section in ("items", "manualItems"):
        entries = payload.get(section)
        if not isinstance(entries, dict):
            continue
        for raw_key, raw_date in entries.items():
            if not isinstance(raw_key, str) or not isinstance(raw_date, str):
                continue
            if "\t" not in raw_key or not raw_date.strip():
                continue
            category, item = raw_key.split("\t", 1)
            result[(category.strip(), item.strip())] = raw_date.strip()
    return result


def apply_release_dates(
    groups: list[dict[str, Any]],
    release_map: dict[tuple[str, str], str],
    name_map: dict[str, str],
) -> tuple[int, int]:
    """発売日を各商品に付与する。対応表に無い商品は releaseDate を付けない。

    商品名は日本語表記と英語表記が入れ替わることがあるため、
    対応表側と商品側の両方を正規化名と別名解決に通してから突き合わせる。
    （対応表のキーは英語表記で固定しているのに、JS側の商品名が
      日本語表記に入れ替わることがあるため、商品側の解決も必要。）

    戻り値は (書き換えた件数, 対応表と一致した件数)。
    """
    normalized: dict[tuple[str, str], str] = {}
    for (category, item), release_date in release_map.items():
        canonical = name_map.get(normalize_name(item), item)
        normalized[(category, normalize_name(canonical))] = release_date
        normalized[(category, normalize_name(item))] = release_date

    changed = 0
    mapped = 0
    for group in groups:
        category = str(group.get("category", ""))
        item = str(group.get("item", ""))
        item_key = normalize_name(item)
        canonical_key = normalize_name(name_map.get(item_key, item))
        release_date = normalized.get((category, item_key)) or normalized.get((category, canonical_key))
        if not release_date:
            continue
        mapped += 1
        if str(group.get("releaseDate", "") or "") != release_date:
            group["releaseDate"] = release_date
            changed += 1
    return changed, mapped


def load_image_map(path: Path) -> dict[tuple[str, str], str]:
    """Load category + item -> image URL mappings. Missing file is non-fatal."""
    if not path.exists():
        print(f"Image map not found; image update skipped: {path}")
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.get("items", payload) if isinstance(payload, dict) else {}
    result: dict[tuple[str, str], str] = {}
    for raw_key, raw_url in items.items():
        if not isinstance(raw_key, str) or not isinstance(raw_url, str) or not raw_url.strip():
            continue
        if "\t" not in raw_key:
            continue
        category, item = raw_key.split("\t", 1)
        result[(category.strip(), item.strip())] = raw_url.strip()
    return result


def apply_images(
    groups: list[dict[str, Any]],
    image_map: dict[tuple[str, str], str],
    report_rows: list[dict[str, Any]],
    name_map: dict[str, str],
) -> tuple[int, int]:
    """Apply mapped images using canonical/normalized product names."""
    normalized_images: dict[tuple[str, str], str] = {}
    for (category, item), url in image_map.items():
        canonical = name_map.get(normalize_name(item), item)
        normalized_images[(category, normalize_name(canonical))] = url
        normalized_images[(category, normalize_name(item))] = url

    changed = 0
    mapped = 0
    for group in groups:
        category = str(group.get("category", ""))
        item = str(group.get("item", ""))
        url = normalized_images.get((category, normalize_name(item)))
        if not url:
            continue
        mapped += 1
        old = str(group.get("image", "") or "")
        if old != url:
            group["image"] = url
            changed += 1
            report_rows.append({
                "category": category,
                "item": item,
                "status": "image_updated",
                "details": json.dumps({"old": old, "new": url}, ensure_ascii=False),
            })
    return changed, mapped

def write_js(path: Path, groups: list[dict[str, Any]]) -> None:
    path.write_text(
        "window.DARUMA_PRICE_GROUPS = "
        + json.dumps(groups, ensure_ascii=False, indent=2)
        + ";\n",
        encoding="utf-8",
    )


def main() -> int:
    args = parse_args()
    js_path = Path(args.js)
    report_path = Path(args.report)
    image_map_path = Path(args.image_map)
    release_map_path = Path(args.release_map)
    xlsx_path = Path(args.xlsx) if args.xlsx else download_xlsx()

    groups = load_js(js_path)
    before_raw = copy.deepcopy(groups)

    existing_name_map = {
        normalize_name(str(g.get("item", ""))): str(g.get("item", ""))
        for g in groups
        if g.get("category") in ("Pokémon", "One Piece")
    }
    sheet_products, name_map, duplicate_sheet_variants, sheet_freshness = read_sheet_products(xlsx_path, existing_name_map)

    # Clean alias duplicates left by older workflow runs before calculating updates.
    groups, removed_alias_duplicates = canonicalize_existing_groups(groups, name_map)
    before = copy.deepcopy(groups)
    before_map = {
        (str(g.get("category", "")), str(g.get("item", ""))): g
        for g in before
    }

    input_errors: list[str] = []
    input_warnings: list[str] = []
    duplicate_errors, duplicate_warnings = validate_duplicate_variants(duplicate_sheet_variants)
    input_errors.extend(duplicate_errors)
    input_warnings.extend(duplicate_warnings)
    input_errors.extend(validate_sheet_freshness(sheet_freshness))
    value_errors, value_warnings = validate_target_values(sheet_products, before_map)
    input_errors.extend(value_errors)
    input_warnings.extend(value_warnings)

    existing_keys = {
        (str(g.get("category", "")), str(g.get("item", ""))) for g in groups
    }
    new_keys = [key for key in sheet_products if key not in existing_keys]

    # Add newly registered products first. Existing product ordering is preserved;
    # each new product is appended to the end of its category block.
    added_count = 0
    for key in new_keys:
        category, item = key
        info = sheet_products[key]
        new_group = {
            "category": category,
            "item": item,
            "image": "",
            "variants": copy.deepcopy(info["variants"]),
        }
        insert_new_group(groups, new_group)
        added_count += 1

    matched_items: set[tuple[str, str]] = set()
    missing_from_sheet: list[tuple[str, str]] = []
    update_count = 0
    report_rows: list[dict[str, Any]] = []
    for item in removed_alias_duplicates:
        report_rows.append({
            "category": "",
            "item": item,
            "status": "alias_duplicate_removed",
            "details": "Merged into canonical product name",
        })

    # Update existing products only. Newly added products already contain the
    # complete sheet variant data and should not be counted as existing updates.
    original_keys = {
        (str(g.get("category", "")), str(g.get("item", ""))) for g in before
    }

    for group in groups:
        key = (str(group.get("category", "")), str(group.get("item", "")))
        info = sheet_products.get(key)

        if key in new_keys:
            report_rows.append({
                "category": key[0],
                "item": key[1],
                "status": "new_added",
                "details": json.dumps({"variants": len(group.get("variants", []))}, ensure_ascii=False),
            })
            continue

        targets = [
            variant
            for variant in group.get("variants", [])
            if variant.get("type") == TARGET_TYPE
            and variant.get("condition") in TARGET_CONDITIONS
        ]
        if not targets:
            continue

        source_by_variant = {}
        if info:
            source_by_variant = {
                (str(v.get("type", "")), str(v.get("condition", ""))): v
                for v in info.get("variants", [])
            }

        matched_any = False
        for variant in targets:
            vkey = (str(variant.get("type", "")), str(variant.get("condition", "")))
            src = source_by_variant.get(vkey)
            if src is None:
                old = {field: variant.get(field) for field in ("stock", "price", "updateDate")}
                variant["stock"] = "ask"
                variant["price"] = "ask"
                variant["updateDate"] = ""
                new = {field: variant.get(field) for field in ("stock", "price", "updateDate")}
                update_count += 1
                report_rows.append({
                    "category": key[0],
                    "item": key[1],
                    "status": "missing_current_variant_ask",
                    "details": json.dumps({
                        "type": vkey[0],
                        "condition": vkey[1],
                        "old": old,
                        "new": new,
                    }, ensure_ascii=False),
                })
                continue

            matched_any = True
            old = {field: variant.get(field) for field in ("stock", "price", "updateDate")}
            for field in ("stock", "price", "updateDate"):
                variant[field] = src[field]
            new = {field: variant.get(field) for field in ("stock", "price", "updateDate")}
            update_count += 1
            report_rows.append({
                "category": key[0],
                "item": key[1],
                "status": "updated" if old != new else "unchanged",
                "details": json.dumps({
                    "type": vkey[0],
                    "condition": vkey[1],
                    "old": old,
                    "new": new,
                }, ensure_ascii=False),
            })

        if matched_any:
            matched_items.add(key)
        elif info is None:
            missing_from_sheet.append(key)
            report_rows.append({
                "category": key[0], "item": key[1], "status": "missing_in_sheet", "details": ""
            })

    # シート整理を反映する場合、ここで対象商品を落とす。
    # 画像適用・並べ替え・検証より前に行い、以降の件数を実際の内容に合わせる。
    pruned_keys: set[tuple[str, str]] = set()
    if args.prune_missing and missing_from_sheet:
        groups, pruned_list = prune_missing_groups(groups, missing_from_sheet)
        pruned_keys = set(pruned_list)
        for key in pruned_list:
            report_rows.append({
                "category": key[0],
                "item": key[1],
                "status": "pruned_missing",
                "details": "Removed because the product no longer exists in the sheet",
            })
        missing_from_sheet = [key for key in missing_from_sheet if key not in pruned_keys]

    # Apply image URLs after new products and price updates are in place.
    image_map = load_image_map(image_map_path)
    image_changed_count, image_mapped_count = apply_images(groups, image_map, report_rows, name_map)

    # 発売日を付与してから並べ替える。対応表が無いときは発売日が付かないため、
    # 並び順は従来（更新日順）のままになる。
    release_map = load_release_map(release_map_path)
    release_changed_count, release_mapped_count = apply_release_dates(groups, release_map, name_map)

    # Initial website display follows the JS array order. Sort by release date
    # so the order stays stable; undated products keep the updateDate order.
    sort_groups_by_release_date(groups)

    # Verify target fields for every product against the workbook.
    mismatches: list[str] = []
    for group in groups:
        key = (str(group.get("category", "")), str(group.get("item", "")))
        info = sheet_products.get(key)
        if not info:
            continue
        source_by_variant = {
            (str(v.get("type", "")), str(v.get("condition", ""))): v
            for v in info.get("variants", [])
        }
        targets = [
            variant
            for variant in group.get("variants", [])
            if variant.get("type") == TARGET_TYPE
            and variant.get("condition") in TARGET_CONDITIONS
        ]
        for variant in targets:
            vkey = (str(variant.get("type", "")), str(variant.get("condition", "")))
            src = source_by_variant.get(vkey)
            if src is None:
                expected_missing = {"stock": "ask", "price": "ask", "updateDate": ""}
                for field, expected_value in expected_missing.items():
                    if variant.get(field) != expected_value:
                        mismatches.append(
                            f"{key} missing variant={vkey} field={field} expected={expected_value!r}"
                        )
                continue
            for field in ("stock", "price", "updateDate"):
                if variant.get(field) != src[field]:
                    mismatches.append(f"{key} variant={vkey} field={field}")

    # Verify newly added products exactly match all registered sheet variants.
    new_variant_mismatches: list[str] = []
    group_map = {
        (str(g.get("category", "")), str(g.get("item", ""))): g for g in groups
    }
    for key in new_keys:
        group = group_map[key]
        expected = sheet_products[key]["variants"]
        # Image validation is handled by apply_images using normalized aliases.
        if group.get("variants") != expected:
            new_variant_mismatches.append(f"new variants differ from sheet: {key}")

    # Verify existing images, product structure and non-target variants did not change.
    protected_changes: list[str] = []
    current_map = {
        (str(g.get("category", "")), str(g.get("item", ""))): g for g in groups
    }
    for old_group in before:
        key = (str(old_group.get("category", "")), str(old_group.get("item", "")))
        new_group = current_map.get(key)
        if not new_group:
            if key not in pruned_keys:
                protected_changes.append(f"existing product removed: {key}")
            continue
        if old_group.get("image") != new_group.get("image"):
            if new_group.get("image") not in set(image_map.values()):
                protected_changes.append(f"unexpected image change: {key}")
        if len(old_group.get("variants", [])) != len(new_group.get("variants", [])):
            protected_changes.append(f"variant count changed: {key}")
            continue
        for old_variant, new_variant in zip(old_group.get("variants", []), new_group.get("variants", [])):
            target = (
                new_variant.get("type") == TARGET_TYPE
                and new_variant.get("condition") in TARGET_CONDITIONS
            )
            if target:
                old_copy = copy.deepcopy(old_variant)
                for field in ("stock", "price", "updateDate"):
                    old_copy[field] = new_variant.get(field)
                if old_copy != new_variant:
                    protected_changes.append(f"protected target field changed: {key}")
            elif old_variant != new_variant:
                protected_changes.append(f"non-target variant changed: {key}")

    duplicate_items = [
        key
        for key, count in Counter(
            (str(g.get("category", "")), str(g.get("item", ""))) for g in groups
        ).items()
        if count > 1
    ]

    for message in input_warnings:
        report_rows.append({
            "category": "", "item": "", "status": "validation_warning", "details": message
        })
    for message in input_errors:
        report_rows.append({
            "category": "", "item": "", "status": "validation_error", "details": message
        })

    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["category", "item", "status", "details"])
        writer.writeheader()
        writer.writerows(report_rows)

    errors: list[str] = list(input_errors)
    if missing_from_sheet:
        errors.append(f"{len(missing_from_sheet)} existing items are missing from the sheet")
    if mismatches:
        errors.append(f"{len(mismatches)} workbook mismatches")
    if new_variant_mismatches:
        errors.append(f"{len(new_variant_mismatches)} new-product mismatches")
    if protected_changes:
        errors.append(f"{len(protected_changes)} protected-field changes")
    if duplicate_items:
        errors.append(f"{len(duplicate_items)} duplicate items")

    print(f"Workbook: {xlsx_path}")
    print(f"Existing matched products: {len(matched_items)}")
    print(f"Existing target variants checked: {update_count}")
    print(f"New products added: {added_count}")
    print(f"Alias duplicates removed: {len(removed_alias_duplicates)}")
    print(f"Image map matches: {image_mapped_count}")
    print(f"Images updated: {image_changed_count}")
    print(f"Release map matches: {release_mapped_count}")
    print(f"Release dates updated: {release_changed_count}")
    for key in new_keys:
        print(f"  ADDED: {key[0]} / {key[1]}")
    print(f"Existing items missing from sheet: {len(missing_from_sheet)}")
    print(f"Mismatches: {len(mismatches)}")
    print(f"New-product mismatches: {len(new_variant_mismatches)}")
    print(f"Pruned missing products: {len(pruned_keys)}")
    print(f"Protected changes: {len(protected_changes)}")
    print(f"Input freshness: {sheet_freshness}")
    print(f"Duplicate input variants detected: {len(duplicate_sheet_variants)}")
    print(f"Fatal conflicting duplicate variants: {len(duplicate_errors)}")
    print(f"Validation warnings: {len(input_warnings)}")
    for warning in input_warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    print(f"Report: {report_path}")

    if errors:
        print("Validation failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"[dry-run] {js_path} は書き換えていません。レポートだけ出力しました。")
        return 0

    write_js(js_path, groups)
    print(f"Updated: {js_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
