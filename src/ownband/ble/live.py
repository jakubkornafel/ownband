"""Live heart rate: TOGGLE_REALTIME_HR (cmd 3). Logs the standard HR characteristic (2a37) and fd4b packets.

Usage: ``python -m ownband.ble.live [seconds]`` (default 20 s).
"""
from __future__ import annotations

import asyncio
import collections
import os
import sys
import time

from bleak import BleakClient

from .sync import Sync, find_device, uuid

HRM = "00002a37-0000-1000-8000-00805f9b34fb"


async def run(seconds: int = 20) -> None:
    d = await find_device()
    if not d:
        sys.exit("Strap not found (check that it is nearby and not connected to another device)")
    seen = collections.Counter()
    with open(os.devnull, "w") as sink:
        s = Sync(sink, seconds)
        orig = s.packet

        def on_packet(ch, p):
            seen[p[0]] += 1
            if p[0] == 40:
                print(time.strftime("%X"), "HR", p[8], "bpm", flush=True)
            orig(ch, p)

        s.packet = on_packet
        async with BleakClient(d, timeout=30) as c:
            s.client = c
            for n in (3, 4, 5, 7):
                await c.start_notify(uuid(n), s.on_notify(n))
            await c.start_notify(HRM, lambda _, x: print(time.strftime("%X"), "HR(2a37)", x[1], flush=True))
            await s.send(3, [1])
            await asyncio.sleep(seconds)
            await s.send(3, [0])
            await asyncio.sleep(1)
    print("packet types:", dict(seen))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    asyncio.run(run(int(argv[0]) if argv else 20))


if __name__ == "__main__":
    main()
