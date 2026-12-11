# SPDX-License-Identifier: GPL-3.0-only
"""PoE2 build and Trade2 command line."""

import argparse
import json
import math
import sqlite3
import subprocess
import sys
from pathlib import Path
from xml.etree.ElementTree import ParseError

import httpx

from .build import analyze, apply_edits, export_build, read_build, snapshot
from .engine import open_engine
from .runtime import bootstrap
from .trade.client import RateLimitedError, SessionError, Trade2Client, TradeError
from .trade.market import recommend
from .watch import watch

GEAR_SLOTS = {
    "Weapon 1",
    "Weapon 2",
    "Helmet",
    "Body Armour",
    "Gloves",
    "Boots",
    "Amulet",
    "Ring 1",
    "Ring 2",
    "Ring 3",
    "Belt",
}


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="python -m poe2", description="PoE2 構築試算與交易市集監看"
    )
    sub = p.add_subparsers(dest="command", required=True)
    setup = sub.add_parser("setup", help="下載並驗證 PoB2 引擎")
    setup.add_argument("--archives", type=Path, help="從本機上游發行檔安裝")
    w = sub.add_parser("watch", help="依已啟用的規則監看低價裝備")
    w.add_argument("--config", type=Path, default=Path("watchlist.toml"))
    w.add_argument("--once", action="store_true", help="只掃描一次")
    for name, help_text in (
        ("analyze", "計算數值、抗性缺口與警告"),
        ("simulate", "試算配置變更"),
        ("export", "匯出可重新匯入 PoB2 的配置"),
        ("upgrades", "市集候選裝備實穿排名"),
    ):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("build", help="PoB2 XML、內含分享碼的文字檔或 pobb.in 連結")
        if name == "analyze":
            cmd.add_argument(
                "--config-options", action="store_true", help="列出可設定的 PoB2 選項"
            )
        if name in ("simulate", "export"):
            cmd.add_argument(
                "--level", type=int, choices=range(1, 101), metavar="1..100"
            )
            cmd.add_argument(
                "--config", action="append", default=[], metavar="KEY=VALUE"
            )
            cmd.add_argument(
                "--equip",
                nargs=2,
                action="append",
                default=[],
                metavar=("SLOT", "ITEM.txt"),
            )
            cmd.add_argument(
                "--gem-level",
                nargs=3,
                type=int,
                action="append",
                default=[],
                metavar=("GROUP", "INDEX", "LEVEL"),
            )
            cmd.add_argument(
                "--node", type=int, action="append", default=[], help="切換天賦節點 ID"
            )
            cmd.add_argument(
                "--out",
                type=Path,
                required=name == "export",
                help="寫出 .xml 或 .txt 分享碼",
            )
        if name == "upgrades":
            cmd.add_argument(
                "--slot",
                action="append",
                help='例：Gloves 或 "Ring 1"，預設為已穿戴的主要部位',
            )
            cmd.add_argument("--league", required=True)
            cmd.add_argument("--budget", type=float, required=True)
            cmd.add_argument(
                "--currency", required=True, help="例如 exalted、divine 或 chaos"
            )
            cmd.add_argument("--stat", help="PoB2 評分指標，例如 TotalEHP")
            cmd.add_argument(
                "--limit", type=int, choices=range(1, 51), default=20, metavar="1..50"
            )
    return p.parse_args(argv)


def run(args):
    if args.command == "setup":
        return {"engine": str(bootstrap(args.archives))}
    if args.command == "watch":
        return watch(args.config, args.once)
    code = read_build(args.build)
    with open_engine() as rpc:
        rpc("import_code", code=code, mode="replace")
        if args.command == "analyze":
            result = analyze(rpc)
            if args.config_options:
                result["configOptions"] = rpc("list_config")["sections"]
            return result
        if args.command == "upgrades":
            if not math.isfinite(args.budget) or args.budget <= 0:
                raise ValueError("--budget must be positive and finite")
            slots = args.slot or [
                s["name"]
                for s in rpc("list_items")["slots"]
                if s.get("selItemId")
                and s["name"] in GEAR_SLOTS
                and not s.get("inactive")
            ]
            if not slots:
                raise ValueError("No equipped gear slot available to compare.")
            reports, errors = [], []
            with Trade2Client() as client:
                for slot in dict.fromkeys(slots):
                    try:
                        reports.append(
                            recommend(
                                rpc,
                                client,
                                slot,
                                args.league,
                                args.budget,
                                args.currency,
                                args.limit,
                                args.stat,
                            )
                        )
                    except (ValueError, TradeError) as exc:
                        errors.append(f"{slot}: {exc}")
                        if isinstance(exc, (RateLimitedError, SessionError)):
                            break
            return {"slots": reports, "errors": errors}
        if args.out and (
            not args.build.startswith("https://")
            and Path(args.build).resolve() == args.out.resolve()
        ):
            raise ValueError("Choose an output path different from the source build.")
        if args.command == "simulate" and not any(
            (args.level, args.config, args.equip, args.gem_level, args.node)
        ):
            raise ValueError("Provide at least one change to simulate.")
        before = snapshot(rpc)
        apply_edits(rpc, args)
        after = snapshot(rpc)
        delta = {
            k: v - before[k]
            for k, v in after.items()
            if type(v) in (float, int)
            and type(before.get(k)) in (float, int)
            and v != before[k]
        }
        result = {
            "before": before,
            "after": after,
            "delta": delta,
            "build": rpc("get_build_info"),
        }
        if args.out:
            export_build(rpc, args.out)
            result["export"] = str(args.out)
        return result


def main(argv=None):
    args = parse_args(argv)
    try:
        result = run(args)
    except (
        ValueError,
        RuntimeError,
        OSError,
        ParseError,
        sqlite3.Error,
        httpx.HTTPError,
        subprocess.SubprocessError,
    ) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return int(bool(result.get("errors")))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
