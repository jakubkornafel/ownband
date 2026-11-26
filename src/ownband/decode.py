"""Decoder for raw WHOOP 5.0 frames (raw/*.jsonl -> 1 Hz samples).

Each line of raw/*.jsonl: {"t": receive time, "ch": characteristic, "type": packet type, "hex": payload}.

Historical packet type 47, p[1] == 18 (len 112, 1 Hz). Offsets in payload p:
    7   u32 LE  unix ts (seconds)                      -- protocol details as documented by the goose
                                                          project (used as a protocol reference only)
    14  u8      HR [bpm]                               -- same reference (HR marker k18)
    15  u8      RR count (0..4)
    16  u16 LE  RR[i] [ms], i < RR count               -- RR/(60000/HR) ~ 0.999 during sleep
    33  f32 LE  motion intensity (empirical: ~0.007 at rest, 0.1-0.6 while moving)
    37,41,45 f32 LE  gravity vector x,y,z [g] (empirical: |g| ~ 1.00)
    65  u16 LE  skin temperature [C x 100] -- confirmed with a strap-removal test: the value drops
                when the strap is taken off and warms up gradually over the first ~10 minutes
                after it is put back on (readings right after WRIST_ON are biased low)
    73  u8      strap state flags: bit4 (16) = rest, bit5 (32) = sleep according to the strap
                -- empirical, undocumented; used for validation only

Events type 48, id 9 / 10 = WRIST_ON / WRIST_OFF (ts u32 @4); while the strap is off,
k=18 is not recorded.
Event type 48, id 3 (BATTERY_LEVEL per the same protocol reference): u16 LE @13 / 10 = battery %
(candidate: decreases monotonically over a day of wear, in parallel with u16 @17 ~ mV).
"""
from __future__ import annotations

import glob
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

from ownband import config


@dataclass(frozen=True)
class Sample:
    """One second from a k=18 historical packet."""
    ts: int                 # unix, seconds
    hr: int                 # bpm (0 = missing)
    rr: tuple[int, ...]     # ms
    motion: float           # motion intensity (f32 @33)
    gravity: tuple[float, float, float]
    skin_temp_raw: int      # u16 @65 (skin temp * 100, confirmed)
    state_flags: int        # u8 @73


@dataclass
class RawData:
    samples: list[Sample] = field(default_factory=list)   # sorted by ts, deduplicated
    battery: list[tuple[int, float]] = field(default_factory=list)  # (ts, %)
    last_rx: float | None = None                           # latest receive time ("t")
    wrist_on: list[int] = field(default_factory=list)      # ts of WRIST_ON events (id 9)
    wrist_off: list[int] = field(default_factory=list)     # ts of WRIST_OFF events (id 10)


def parse_k18(p: bytes) -> Sample | None:
    """Payload type 47 / k=18 -> Sample (None if the frame is too short or of another type)."""
    if len(p) < 75 or p[0] != 47 or p[1] != 18:
        return None
    n = min(p[15], 4)
    rr = tuple(struct.unpack_from("<H", p, 16 + 2 * i)[0] for i in range(n))
    motion, gx, gy, gz = struct.unpack_from("<ffff", p, 33)
    return Sample(
        ts=struct.unpack_from("<I", p, 7)[0],
        hr=p[14],
        rr=rr,
        motion=motion,
        gravity=(gx, gy, gz),
        skin_temp_raw=struct.unpack_from("<H", p, 65)[0],
        state_flags=p[73],
    )


def parse_battery_event(p: bytes) -> tuple[int, float] | None:
    """Event type 48 id 3 -> (ts, battery %)."""
    if len(p) < 15 or p[0] != 48 or p[2] != 3:
        return None
    ts = struct.unpack_from("<I", p, 4)[0]
    return ts, struct.unpack_from("<H", p, 13)[0] / 10


WRIST_ON, WRIST_OFF = 9, 10


def parse_wrist_event(p: bytes) -> tuple[int, int] | None:
    """Event type 48 id 9/10 -> (id, ts)."""
    if len(p) < 8 or p[0] != 48 or p[2] not in (WRIST_ON, WRIST_OFF):
        return None
    return p[2], struct.unpack_from("<I", p, 4)[0]


def load_raw(pattern: str | Path | None = None) -> RawData:
    """Read all raw files and deduplicate by ts (a later file wins).

    ``pattern`` defaults to ``<raw_dir>/*.jsonl`` from the current configuration.
    """
    if pattern is None:
        pattern = config.get().raw_dir / "*.jsonl"
    by_ts: dict[int, Sample] = {}
    battery: dict[int, float] = {}
    wrist: set[tuple[int, int]] = set()
    last_rx = None
    for fn in sorted(glob.glob(str(pattern))):
        with open(fn) as f:
            for line in f:
                try:
                    r = json.loads(line)
                    p = bytes.fromhex(r["hex"])
                except (ValueError, KeyError):
                    continue  # truncated line (e.g. an interrupted sync)
                last_rx = max(last_rx or 0, r.get("t", 0))
                if r["type"] == 47:
                    s = parse_k18(p)
                    if s is not None:
                        by_ts[s.ts] = s
                elif r["type"] == 48:
                    b = parse_battery_event(p)
                    if b is not None:
                        battery[b[0]] = b[1]
                    w = parse_wrist_event(p)
                    if w is not None:
                        wrist.add(w)
    return RawData(
        samples=[by_ts[t] for t in sorted(by_ts)],
        battery=sorted(battery.items()),
        last_rx=last_rx,
        wrist_on=sorted(t for i, t in wrist if i == WRIST_ON),
        wrist_off=sorted(t for i, t in wrist if i == WRIST_OFF),
    )
