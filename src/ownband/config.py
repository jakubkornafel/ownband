"""Runtime configuration, read from environment variables.

Sources, in priority order (first wins):
  1. the process environment,
  2. ``./.env`` in the current working directory,
  3. ``$XDG_CONFIG_HOME/ownband/env`` (default ``~/.config/ownband/env``).

Every setting has a sensible default, so a fresh checkout works with no configuration.
See ``.env.example`` for the full list.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import APP_NAME


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


ENV_FILES = (Path.cwd() / ".env", _config_home() / "ownband" / "env")


def _read_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = path.read_text()
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip().removeprefix("export ").strip()] = value.strip().strip('"').strip("'")
    return out


def load_env_files() -> None:
    """Merge env files into ``os.environ`` without overriding variables that are already set."""
    for path in ENV_FILES:
        for key, value in _read_env_file(path).items():
            os.environ.setdefault(key, value)


def _system_tz() -> str:
    """IANA name of the system time zone (falls back to UTC)."""
    if os.environ.get("TZ"):
        return os.environ["TZ"].lstrip(":")
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return "UTC"


def _int(name: str, default: int | None) -> int | None:
    raw = os.environ.get(name, "")
    try:
        return int(raw) if raw.strip() else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    raw_dir: Path
    export_dir: Path
    models_dir: Path
    tz: ZoneInfo
    device_address: str | None      # optional; skip discovery and connect to this BLE address
    device_name_prefix: str         # discovery: first device whose name starts with this prefix
    device_label: str               # written to meta.json
    age: int | None                 # optional; selects the age band of the population reference
    coach_provider: str             # auto | anthropic | claude-cli | off
    coach_model: str
    coach_cli_model: str
    coach_effort: str
    claude_bin: str | None
    host: str
    port: int
    allowed_hosts: tuple[str, ...]  # extra Host header values accepted by the server (host or host:port)

    @property
    def app_name(self) -> str:
        return APP_NAME


@lru_cache(maxsize=1)
def get() -> Settings:
    load_env_files()
    env = os.environ.get
    data = Path(env("OWNBAND_DATA_DIR", "data")).expanduser()
    tz_name = env("OWNBAND_TZ") or _system_tz()
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")
    return Settings(
        data_dir=data,
        raw_dir=Path(env("OWNBAND_RAW_DIR", str(data / "raw"))).expanduser(),
        export_dir=Path(env("OWNBAND_EXPORT_DIR", str(data / "export"))).expanduser(),
        models_dir=Path(env("OWNBAND_MODELS_DIR", "models")).expanduser(),
        tz=tz,
        device_address=env("OWNBAND_DEVICE_ADDRESS") or None,
        device_name_prefix=env("OWNBAND_DEVICE_NAME_PREFIX", "WHOOP"),
        device_label=env("OWNBAND_DEVICE_LABEL", "WHOOP 5.0"),
        age=_int("OWNBAND_AGE", None),
        coach_provider=env("OWNBAND_COACH_PROVIDER", "auto"),
        coach_model=env("OWNBAND_COACH_MODEL", "claude-opus-5-5"),
        coach_cli_model=env("OWNBAND_COACH_CLI_MODEL", "opus"),
        coach_effort=env("OWNBAND_COACH_EFFORT", "medium"),
        claude_bin=env("CLAUDE_BIN") or None,
        host=env("OWNBAND_HOST", "127.0.0.1"),
        port=_int("OWNBAND_PORT", 8799) or 8799,
        allowed_hosts=tuple(h.strip().lower() for h in env("OWNBAND_ALLOWED_HOSTS", "").split(",") if h.strip()),
    )
