"""Download history from a WHOOP 5.0 strap over BLE and save raw frames to ``<raw_dir>/*.jsonl``.

Protocol details as documented by the goose project (used as a protocol reference only; this is an
independent Python implementation):
GET_DATA_RANGE(34) -> SEND_HISTORICAL_DATA(22) -> after HistoryEnd, ACK with HISTORICAL_DATA_RESULT(23).

Usage: ``python -m ownband.ble.sync [seconds]`` (default 600 s).
"""
from __future__ import annotations

import asyncio
import collections
import json
import struct
import sys
import time
import zlib

from bleak import BleakClient, BleakScanner

from ownband import config

SCAN_TIMEOUT_S = 30
T_CMD, T_RESP, T_EVENT, T_HIST, T_META, T_PMETA = 35, 36, 48, 47, 49, 56


def uuid(n: int) -> str:
    """UUID of the vendor GATT characteristic number ``n``."""
    return f"fd4b000{n}-cce1-4033-93ce-002d5875f58a"


def crc16(b):
    c = 0xffff
    for x in b:
        c ^= x
        for _ in range(8):
            c = (c >> 1) ^ 0xa001 if c & 1 else c >> 1
    return c


def frame(seq, cmd, data=b""):
    p = bytes([T_CMD, seq, cmd]) + bytes(data)
    p += b"\0" * ((4 - len(p) % 4) % 4)
    h = bytes([0xaa, 1]) + struct.pack("<H", len(p) + 4) + bytes([0, 1])
    return h + struct.pack("<H", crc16(h)) + p + struct.pack("<I", zlib.crc32(p))


async def find_device(timeout: float = SCAN_TIMEOUT_S):
    """Locate the strap: by configured address if set, otherwise by name prefix."""
    cfg = config.get()
    if cfg.device_address:
        return await BleakScanner.find_device_by_address(cfg.device_address, timeout=timeout)
    prefix = cfg.device_name_prefix
    return await BleakScanner.find_device_by_filter(
        lambda d, _adv: bool(d.name) and d.name.startswith(prefix), timeout=timeout)


class Sync:
    def __init__(self, out, secs):
        self.out, self.secs = out, secs
        self.buf = collections.defaultdict(bytes)
        self.seq = 57
        self.counts = collections.Counter()
        self.ack_payload = None
        self.done = asyncio.Event()
        self.last = time.time()
        self.hr = []
        self.client = None
        self._tasks = set()

    def on_notify(self, ch):
        def cb(_, d):
            self.buf[ch] += bytes(d)
            self.drain(ch)
        return cb

    def drain(self, ch):
        b = self.buf[ch]
        while True:
            i = b.find(b"\xaa")
            if i < 0:
                b = b""
                break
            b = b[i:]
            if len(b) < 8:
                break
            ln = struct.unpack_from("<H", b, 2)[0]
            if len(b) < 8 + ln:
                break
            p = b[8:8 + ln - 4]
            b = b[8 + ln:]
            self.packet(ch, p)
        self.buf[ch] = b

    def packet(self, ch, p):
        self.last = time.time()
        t = p[0]
        self.counts[t] += 1
        self.out.write(json.dumps({"t": time.time(), "ch": ch, "type": t, "hex": p.hex()}) + "\n")
        if t == T_RESP:
            print(f"  resp cmd={p[2]} body={p[3:12].hex()}", flush=True)
        elif t in (T_META, T_PMETA):
            kind = p[2] if t == T_META else p[2] | p[3] << 8
            print(f"  meta kind={kind} len={len(p)}", flush=True)
            if kind == 2 and len(p) > 21:      # HistoryEnd -> ACK
                self.ack_payload = bytes([1]) + p[13:21]
                task = asyncio.get_event_loop().create_task(self.send(23, self.ack_payload))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
            elif kind == 3:                     # HistoryComplete
                self.done.set()
        elif t == T_EVENT:
            print(f"  event id={p[2]}", flush=True)
        elif t == 40:                           # realtime data (HR)
            self.hr.append(p.hex())

    async def send(self, cmd, data=b""):
        self.seq = self.seq + 1 if self.seq < 255 else 57
        print(f"-> cmd {cmd} seq {self.seq} {bytes(data).hex()}", flush=True)
        await self.client.write_gatt_char(uuid(2), frame(self.seq, cmd, data), response=True)


async def run(seconds: int = 600) -> str:
    """Run one history sync for at most ``seconds``; returns the path of the raw file written."""
    d = await find_device()
    if not d:
        sys.exit("Strap not found (check that it is nearby and not connected to another device)")
    raw_dir = config.get().raw_dir
    raw_dir.mkdir(parents=True, exist_ok=True)
    fn = str(raw_dir / f"{time.strftime('%Y%m%d-%H%M%S')}.jsonl")
    with open(fn, "w") as out:
        s = Sync(out, seconds)
        async with BleakClient(d, timeout=30) as c:
            s.client = c
            for n in (3, 4, 5, 7):
                await c.start_notify(uuid(n), s.on_notify(n))
            print("connected, writing to", fn, flush=True)
            await s.send(34)                # GET_DATA_RANGE
            await asyncio.sleep(3)
            await s.send(22)                # SEND_HISTORICAL_DATA
            start = time.time()
            while not s.done.is_set() and time.time() - start < seconds:
                await asyncio.sleep(1)
                if time.time() - s.last > 30:
                    print("no data for 30 s, stopping", flush=True)
                    break
                if int(time.time() - start) % 10 == 0:
                    print(f"  packets: {dict(s.counts)}", flush=True)
            await asyncio.sleep(2)
    print("DONE", dict(s.counts), "->", fn)
    return fn


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    asyncio.run(run(int(argv[0]) if argv else 600))


if __name__ == "__main__":
    main()
