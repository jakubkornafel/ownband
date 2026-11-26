"""Coach: a chat agent that explains your own data.

Every request = system prompt (coach/system_prompt.md) + one app-specific line
+ a <data> block built from the export (last 30 nights summarised, last 3 nights/days in detail)
+ <methodology> (docs/methodology.md, when available) + the conversation history.

Providers (``OWNBAND_COACH_PROVIDER``):
  anthropic   -- Anthropic API, needs ANTHROPIC_API_KEY and the ``anthropic`` package (``pip install ownband[coach]``)
  claude-cli  -- the local Claude Code CLI (``claude -p``) with its own login
  auto        -- anthropic when a key is set, otherwise claude-cli when the CLI is installed (default)
  off         -- disabled
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from .. import APP_NAME, config

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
PROMPT_FILE = HERE / "system_prompt.md"
MAX_TURNS = 24
LANG_NAMES = {"pl": "Polish", "en": "English", "es": "Spanish"}

NIGHT_SCALARS = ["date", "sleep_start", "sleep_end", "time_in_bed_min", "asleep_min", "awake_min", "efficiency_pct",
                 "stages_min", "stages_method", "hrv_rmssd_ms", "hrv_rmssd_baseline_ms", "rhr_bpm", "rhr_baseline_bpm",
                 "resp_rate_bpm", "skin_temp_delta_c", "recovery_pct", "recovery_basis", "baseline_nights",
                 "hrv_ref_ms", "rhr_ref_bpm", "reference", "data_quality"]


def _have_sdk() -> bool:
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def _claude_bin() -> str | None:
    cfg = config.get()
    return cfg.claude_bin or shutil.which("claude")


def providers() -> dict[str, bool]:
    return {"anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")) and _have_sdk(),
            "claude-cli": bool(_claude_bin())}


def active_provider() -> str | None:
    want, have = config.get().coach_provider, providers()
    if want == "off":
        return None
    if want in have:
        return want if have[want] else None
    return "anthropic" if have["anthropic"] else ("claude-cli" if have["claude-cli"] else None)


def status() -> dict:
    cfg, prov = config.get(), active_provider()
    model = cfg.coach_model if prov == "anthropic" else (cfg.coach_cli_model if prov else None)
    return {"provider": prov, "model": model, "providers": providers()}


# ---------- data context ----------
def _load(name, default):
    try:
        return json.loads((config.get().export_dir / name).read_text())
    except (OSError, ValueError):
        return default


def _downsample(series, key, step_min=15):
    """Bucket means every step_min minutes: compact, but keeps the shape of the night."""
    out, bucket, start = [], [], None
    for p in series or []:
        v = p.get(key)
        if v is None:
            continue
        t = datetime.fromisoformat(p["t"])
        if start is None or (t - start).total_seconds() >= step_min * 60:
            if bucket:
                out.append([start.strftime("%H:%M"), round(sum(bucket) / len(bucket), 1)])
            start, bucket = t, []
        bucket.append(v)
    if bucket:
        out.append([start.strftime("%H:%M"), round(sum(bucket) / len(bucket), 1)])
    return out


def data_block() -> str:
    nights = [n for n in _load("nights.json", []) if isinstance(n, dict)]
    nights = sorted(nights, key=lambda n: n.get("date", ""))[-30:]
    days = [d for d in _load("days.json", []) if isinstance(d, dict)]
    days = sorted(days, key=lambda d: d.get("date", ""))[-3:]
    payload = {
        "meta": _load("meta.json", {}),
        "nights_last30_summary": [{k: n.get(k) for k in NIGHT_SCALARS if k in n} for n in nights],
        "nights_last3_detail": [{
            "date": n.get("date"),
            "hypnogram": [[datetime.fromisoformat(h["t"]).strftime("%H:%M"), h["state"]]
                          for h in n.get("hypnogram") or []],
            "hr_15min": _downsample(n.get("hr_series"), "bpm"),
            "hrv_rmssd_15min": _downsample(n.get("hrv_series"), "rmssd_ms"),
        } for n in nights[-3:]],
        "days_last3": [{**{k: v for k, v in d.items() if k != "hr_hourly"},
                        "hr_hourly": [[h.get("hour"), h.get("avg"), h.get("min"), h.get("max")]
                                      for h in d.get("hr_hourly") or []]} for d in days],
        "notes": ("hr_hourly rows = [hour, avg, min, max] bpm; *_15min rows = [local time, mean]; "
                  "hypnogram rows = [local time, state from then on]; recovery_basis 'provisional' = "
                  "fewer than 3 nights of personal baseline, compared against a population reference"),
    }
    out = f"<data>\n{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n</data>"
    method = Path(os.environ.get("OWNBAND_METHODOLOGY_FILE", REPO_ROOT / "docs" / "methodology.md"))
    try:
        out += f"\n<methodology>\n{method.read_text()}\n</methodology>"
    except OSError:
        pass
    return out


def system_parts(lang: str) -> tuple[str, str, str]:
    base = PROMPT_FILE.read_text()
    now = datetime.now(config.get().tz).strftime("%Y-%m-%d %H:%M %Z")
    app = (f"\n\nApp note: you are shown inside {APP_NAME}'s chat tab on a phone. Current local time: {now}. "
           f"The app UI language is {LANG_NAMES.get(lang, 'English')}; reply in the language of the user's latest "
           "message. Use short paragraphs and simple lists; no tables.")
    return base, app, data_block()


def clean_history(msgs: list) -> list[dict]:
    out: list[dict] = []
    for m in msgs[-MAX_TURNS:]:
        role, content = m.get("role"), str(m.get("content", ""))[:8000]
        if role in ("user", "assistant") and content.strip():
            if out and out[-1]["role"] == role:
                out[-1]["content"] += "\n\n" + content
            else:
                out.append({"role": role, "content": content})
    while out and out[0]["role"] != "user":
        out.pop(0)
    if not out or out[-1]["role"] != "user":
        raise ValueError("last message must be from the user")
    return out


# ---------- providers ----------
def stream_anthropic(history, lang, emit) -> None:
    import anthropic

    cfg = config.get()
    base, app, data = system_parts(lang)
    client = anthropic.Anthropic()
    with client.beta.messages.stream(
        model=cfg.coach_model,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": cfg.coach_effort},
        system=[
            {"type": "text", "text": base + app},
            {"type": "text", "text": data, "cache_control": {"type": "ephemeral"}},
        ],
        messages=history,
    ) as stream:
        for text in stream.text_stream:
            emit(text)
        final = stream.get_final_message()
    if final.stop_reason == "refusal":
        raise RuntimeError("refusal")


def stream_cli(history, lang, emit) -> None:
    cfg = config.get()
    base, app, data = system_parts(lang)
    convo = "\n\n".join(f"<{m['role']}>\n{m['content']}\n</{m['role']}>" for m in history[:-1])
    prompt = (f"<conversation_so_far>\n{convo}\n</conversation_so_far>\n\n" if convo else "") + history[-1]["content"]
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(base + app + "\n\n" + data)
        sys_file = f.name
    cmd = [_claude_bin() or "claude", "-p", "--model", cfg.coach_cli_model, "--system-prompt-file", sys_file,
           "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
           "--output-format", "stream-json", "--include-partial-messages", "--verbose"]
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, cwd=tempfile.gettempdir())
        timer = threading.Timer(300, proc.kill)
        timer.start()
        proc.stdin.write(prompt)
        proc.stdin.close()
        got, err = False, None
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "stream_event":
                e = ev.get("event", {})
                if e.get("type") == "content_block_delta" and e.get("delta", {}).get("type") == "text_delta":
                    got = True
                    emit(e["delta"]["text"])
            elif ev.get("type") == "result" and ev.get("is_error"):
                err = ev.get("result") or "claude -p error"
        proc.wait()
        timer.cancel()
        if err or (proc.returncode and not got):
            raise RuntimeError(err or proc.stderr.read()[-500:] or f"claude exited {proc.returncode}")
    finally:
        os.unlink(sys_file)


def chat(history: list[dict], lang: str, send) -> None:
    """Run one chat turn, streaming events through ``send(event, data)``. Falls back to the CLI in auto mode."""
    prov = active_provider()
    order = [prov]
    if prov == "anthropic" and config.get().coach_provider == "auto" and providers()["claude-cli"]:
        order.append("claude-cli")
    sent = {"any": False}

    def emit(text):
        sent["any"] = True
        send(None, {"t": text})

    last_err: Exception | None = None
    for p in order:
        try:
            send("meta", {"provider": p})
            (stream_anthropic if p == "anthropic" else stream_cli)(history, lang, emit)
            send("done", {"provider": p})
            return
        except (BrokenPipeError, ConnectionResetError):
            raise
        except Exception as e:  # noqa: BLE001 -- reported to the client; try the next provider
            last_err = e
            if sent["any"]:
                break
    send("error", {"error": "refusal" if str(last_err) == "refusal" else "provider_error",
                   "detail": f"{type(last_err).__name__}: {str(last_err)[:300]}"})
