# SPDX-License-Identifier: GPL-3.0-only
"""Search the PoE2 market and run real PoB2 item comparisons."""

import json
import math

from .client import QueryTooComplexError, TradeError, trade_web_url
from .item_text import trade_item_text
from .listings import compact_listing
from .query import (
    apply_trade_filters,
    candidate_count_body,
    weighted_body,
    weighted_search_url,
)


def find_listings(client, league, body, limit):
    result = client.search(league, body)
    query_id, ids = result.get("id"), result.get("result")
    if not isinstance(query_id, str) or not query_id or not isinstance(ids, list):
        raise TradeError("Trade2 returned an incomplete search result.")
    if any(not isinstance(i, str) or not i.isalnum() for i in ids[:limit]):
        raise TradeError("Trade2 returned an invalid listing ID.")
    entries = client.fetch(ids[:limit], query_id)
    wanted = set(ids[:limit])
    return trade_web_url(league, query_id), [
        e for e in entries if e.get("id") in wanted
    ]


def within_budget(row, currency, cap):
    return (
        row.price_currency == currency
        and row.price_amount is not None
        and math.isfinite(row.price_amount)
        and 0 < row.price_amount <= cap
    )


def recommend(rpc, client, slot, league, budget, currency, limit=20, stat=None):
    params = {"slotName": slot}
    if stat:
        params["stat"] = stat
    generated = rpc("trade_generate_query", **params, league=league)
    if generated.get("error") or not generated.get("queryJson"):
        raise ValueError(
            f"{slot}: {generated.get('error') or 'PoB2 could not generate a query'}"
        )
    weighted = weighted_body(json.loads(generated["queryJson"]), max_filters=24)
    # A higher-level candidate cannot replace the equipped item yet.
    filters = weighted["query"].setdefault("filters", {})
    req = filters.setdefault("req_filters", {}).setdefault("filters", {})
    req.setdefault("lvl", {})["max"] = rpc("get_build_info")["level"]
    apply_trade_filters(weighted, currency=currency, budget=budget)
    body = weighted if client.logged_in else candidate_count_body(weighted)
    try:
        url, entries = find_listings(client, league, body, limit)
    except QueryTooComplexError:
        if not client.logged_in:
            raise
        url, entries = find_listings(
            client, league, candidate_count_body(weighted), limit
        )
    except TradeError as exc:
        raise type(exc)(
            f"{exc}\nPoB2 market search: {weighted_search_url(league, weighted)}"
        ) from exc
    rows = {}
    items = []
    for entry in entries:
        row = compact_listing(entry)
        if within_budget(row, currency, budget):
            rows[row.id] = row
            items.append({"id": row.id, "itemText": trade_item_text(entry)})
    evaluated = (
        rpc("trade_eval_items", items=items, **params)["results"] if items else []
    )
    upgrades = []
    for result in evaluated:
        row = rows[result["id"]]
        row.apply_eval(result)
        if row.valid and row.score_delta > 0:
            upgrades.append(row.to_dict())
    upgrades.sort(key=lambda r: r["score_delta"], reverse=True)
    text_by_id = {item["id"]: item["itemText"] for item in items}
    for rank, row in enumerate(upgrades, 1):
        row.update(rank=rank, itemText=text_by_id[row["id"]])
    return {
        "slot": slot,
        "league": league,
        "currentItem": generated["equippedItem"],
        "stat": generated["stat"],
        "ehpWeight": generated["ehpWeight"],
        "url": url,
        "fetched": len(entries),
        "evaluated": sum(bool(r.get("valid")) for r in evaluated),
        "upgrades": upgrades,
    }
