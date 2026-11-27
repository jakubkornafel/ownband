"""Command-line entry point: ``ownband <command>``."""
from __future__ import annotations

import argparse
import asyncio
import sys

from . import APP_NAME, __version__


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ownband", description=f"{APP_NAME}: local-first recovery and sleep analysis")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sync", help="download history from the band over Bluetooth into the raw dir")
    s.add_argument("seconds", nargs="?", type=int, default=600, help="maximum sync time (default 600)")
    lv = sub.add_parser("live", help="print real-time heart rate from the band")
    lv.add_argument("seconds", nargs="?", type=int, default=20)
    sub.add_parser("analyze", help="raw frames -> export/{nights,days,meta}.json")
    sub.add_parser("train-stages", help="train the sleep-stage model on the PhysioNet sleep-accel dataset")
    sv = sub.add_parser("serve", help="serve the dashboard, the data and the Coach API")
    sv.add_argument("--host")
    sv.add_argument("--port", type=int)
    sub.add_parser("config", help="print the effective configuration")

    a = ap.parse_args(argv)
    if a.cmd == "sync":
        from .ble import sync
        asyncio.run(sync.run(a.seconds))
        return 0
    if a.cmd == "live":
        from .ble import live
        return asyncio.run(live.run(a.seconds)) or 0
    if a.cmd == "analyze":
        from .analysis import pipeline
        return pipeline.main()
    if a.cmd == "train-stages":
        from .analysis import train_stages
        return train_stages.main() or 0
    if a.cmd == "serve":
        from . import server
        server.serve(a.host, a.port)
        return 0
    if a.cmd == "config":
        from . import config
        from .coach import server as coach
        cfg = config.get()
        for k, v in cfg.__dict__.items():
            print(f"{k:20} {v}")
        print(f"{'coach':20} {coach.status()}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
