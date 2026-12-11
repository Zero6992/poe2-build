# SPDX-License-Identifier: GPL-3.0-only
"""Read a PoB2 build, calculate with its active sets, and export a separate copy."""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path
from xml.etree import ElementTree

import httpx

from .share_codec import MAX_SHARE_XML_BYTES, share_code_to_xml, xml_to_share_code

METRICS = (
    "FullDPS",
    "CombinedDPS",
    "MinionCombinedDPS",
    "TotalEHP",
    "Life",
    "EnergyShield",
    "Mana",
    "Spirit",
    "SpiritUnreserved",
    "Armour",
    "Evasion",
    "BlockChance",
    "FireResist",
    "ColdResist",
    "LightningResist",
    "ChaosResist",
    "PhysicalMaximumHitTaken",
    "FireMaximumHitTaken",
    "ColdMaximumHitTaken",
    "LightningMaximumHitTaken",
    "ChaosMaximumHitTaken",
)


def read_build(source: str) -> str:
    if m := re.fullmatch(r"https://pobb\.in/([A-Za-z0-9_-]+)/?", source):
        with httpx.stream("GET", f"https://pobb.in/{m[1]}/raw", timeout=25) as res:
            res.raise_for_status()
            data = bytearray()
            for chunk in res.iter_bytes():
                data.extend(chunk)
                if len(data) > 4 * 1024**2:
                    raise ValueError("pobb.in build exceeds the PoB2 import size limit")
        raw = data.decode("utf-8-sig").strip()
    else:
        path = Path(source)
        if path.stat().st_size > MAX_SHARE_XML_BYTES:
            raise ValueError("PoB2 input exceeds 64 MiB")
        raw = path.read_text(encoding="utf-8-sig").strip()
    xml = raw if raw.startswith("<") else share_code_to_xml(raw)
    root = ElementTree.fromstring(xml)
    if root.tag != "PathOfBuilding2" or root.find("Build") is None:
        raise ValueError("Expected a PoE2 <PathOfBuilding2> build.")
    return xml_to_share_code(xml)


def snapshot(rpc):
    stats = rpc("get_stats")["stats"]
    return {k: stats[k] for k in METRICS if k in stats}


def analyze(rpc):
    info = rpc("get_build_info")
    audit = rpc("deep_audit_probe")
    diagnostics = rpc("get_engine_diagnostics")
    warnings = [w["raw"] for w in rpc("get_sidebar")["warnings"]]
    warnings.extend(diagnostics.get("engineWarnings", []))
    if info["treeVersion"] != "1_0":
        warnings.append(
            f"天賦樹 {info['treeVersion']} 與引擎目標 1.0 不同，請在對應版本的 PoB2 複核。"
        )
    findings = []
    for element, values in audit["resists"].items():
        target = 0 if element == "Chaos" else values["cap"]
        if values["final"] < target:
            findings.append(
                {
                    "stat": element + "Resist",
                    "current": values["final"],
                    "target": target,
                    "missing": target - values["final"],
                }
            )
    if audit["spirit"]["overloaded"]:
        findings.append(
            {
                "stat": "SpiritUnreserved",
                "current": audit["spirit"]["unreserved"],
                "target": 0,
            }
        )
    equipment = rpc("list_items")
    skills = rpc("list_skills")
    red = rpc("red_text_probe")
    return {
        "game": "poe2",
        "pobVersion": audit["pob2Version"],
        "targetGamePatch": "1.0",
        "build": info,
        "stats": snapshot(rpc),
        "findings": findings,
        "resists": audit["resists"],
        "skills": skills.get("groups", []),
        "equipment": {
            s["name"]: s["selItemId"] for s in equipment["slots"] if s.get("selItemId")
        },
        "items": [
            {k: i[k] for k in ("id", "name", "baseName") if k in i}
            for i in equipment["items"]
        ],
        "spirit": audit["spirit"],
        "unmodelled": {
            k: red[k] for k in ("items", "passives", "unsimulatedSkills") if red.get(k)
        },
        "warnings": warnings,
    }


def apply_edits(rpc, args):
    if args.level is not None:
        rpc("set_build_field", field="level", value=args.level)
    if args.config:
        options = {
            row["var"]: row
            for section in rpc("list_config")["sections"]
            for row in section["items"]
        }
        for entry in args.config:
            key, sep, raw = entry.partition("=")
            option = options.get(key)
            if not sep or option is None:
                raise ValueError(f"Unknown configuration or missing KEY=VALUE: {entry}")
            try:
                val = json.loads(raw)
            except ValueError:
                val = raw
            kind = option["type"]
            if kind == "check" and type(val) is not bool:
                raise ValueError(f"{key} expects true or false")
            if kind in ("integer", "count", "countAllowZero", "float") and (
                type(val) not in (int, float)
                or not math.isfinite(val)
                or (kind != "float" and val != int(val))
            ):
                raise ValueError(f"{key} expects a numeric {kind}")
            rpc("set_config", var=key, value=val)
    for slot, item_path in args.equip:
        slots = {s["name"] for s in rpc("list_items")["slots"]}
        if slot not in slots:
            raise ValueError(f"Unknown PoB2 slot: {slot}")
        rpc(
            "add_item",
            slotName=slot,
            raw=Path(item_path).read_text(encoding="utf-8-sig"),
            equip=True,
        )
    for node in args.node:
        before = rpc("get_tree_state")["allocatedNodes"]
        result = rpc("tree_click", id=node)
        after = rpc("get_tree_state")["allocatedNodes"]
        if result.get("blocked") or (node in before) == (node in after):
            raise ValueError(f"PoB2 could not toggle node {node}.")
    for group, index, level in args.gem_level:
        if min(group, index, level) < 1:
            raise ValueError("Gem group, index and level must be positive")
        rpc("set_gem", group=group, index=index, level=level)


def export_build(rpc, destination: Path):
    if destination.suffix.lower() not in (".xml", ".txt"):
        raise ValueError("Use .xml for PoB2 XML or .txt for an import code.")
    code = rpc("export_code")["code"]
    content = share_code_to_xml(code) if destination.suffix.lower() == ".xml" else code
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=destination.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(name, destination)
    finally:
        Path(name).unlink(missing_ok=True)
