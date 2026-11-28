"""Translate chat syntax; parameter validity belongs to the CLI core."""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path

CUSTOM_REQUEST_RE = re.compile(
    r"^\s*/v-custom(?:\s(?P<tail>[\s\S]*))?\Z", re.IGNORECASE,
)

COMMAND_TO_FMT = {
    "v": None, "预览": None, "vp": "png",
    "vg": "gif", "vgc": "gif", "vgcl": "gif", "vv": "mp4",
}
CONVERT_ALIASES = {
    "0": "osu",
    "1": "taiko", "t": "taiko", "taiko": "taiko",
    "2": "ctb", "c": "ctb", "ctb": "ctb", "catch": "ctb",
    "3": "mania", "m": "mania", "mania": "mania",
}
SCORE_URL_RE = re.compile(
    r"https?://osu\.ppy\.sh/scores/([0-9]+)/?(?:[?#].*)?", re.IGNORECASE,
)


@dataclass(frozen=True)
class PreviewRequest:
    bid: str | None = None
    input_file: str | None = None
    fmt: str | None = None
    convert: str | None = None
    mods: tuple[str, ...] = ()
    time_points: tuple[str, ...] = ()
    duration_time: float | None = None
    taiko_gap: str | None = None
    no_cache: bool = False
    bg: bool = False
    full_video: bool = False
    config_profile: str = "default"
    gif_duration_ms: int | float | None = None
    cli_args: tuple[str, ...] | None = None
    score_id: str | None = None
    user: str | None = None
    score_select: str | None = None
    replay_mode: str | None = None
    include_fails: bool = False

    @property
    def is_replay(self) -> bool:
        return (
            self.score_id is not None or self.user is not None
            or self.score_select is not None or self.replay_mode is not None
            or self.include_fails
            or (self.input_file is not None and Path(self.input_file).suffix.lower() == ".osr")
        )


def parse_custom_request(raw_tail: str) -> PreviewRequest:
    # Use the same quoting rules on every host; never interpret shell commands.
    # Only inspect --fmt for queue selection; leave all arguments untouched.
    args = tuple(shlex.split(raw_tail, comments=False, posix=True))
    fmt = None
    for index, arg in enumerate(args):
        if arg == "--":
            break
        if arg.startswith("--fmt="):
            fmt = arg.partition("=")[2]
        elif arg == "--fmt" and index + 1 < len(args):
            fmt = args[index + 1]
    return PreviewRequest(fmt=fmt, full_video=fmt == "mp4", cli_args=args)


def parse_request(
    command: str, raw_tail: str, *, allow_missing_bid: bool = False,
) -> PreviewRequest:
    command = command.lower()
    fmt = COMMAND_TO_FMT[command]
    profile = command if command in {"vgc", "vgcl"} else "default"
    tail = raw_tail.strip()
    if not tail and not allow_missing_bid:
        return PreviewRequest(fmt=fmt, config_profile=profile)

    convert = None
    if tail.startswith((":", "：")):
        spec = tail[1:].lstrip()
        match = re.match(r"(taiko|catch|mania|ctb|[tcm0123])", spec, re.I)
        if match:
            convert = CONVERT_ALIASES[match[0].lower()]
            tail = spec[match.end():].lstrip()
        else:
            # Unknown conversion values are still passed through for CLI errors.
            parts = spec.split(maxsplit=1)
            convert = parts[0] if parts else ""
            tail = parts[1] if len(parts) > 1 else ""

    # Extract named values before normalizing chat syntax. Usernames may contain
    # spaces, '+', flags or mixed case; quoted contents must remain literal.
    replay_options = {}
    remaining = []
    for token in shlex.split(tail, comments=False, posix=True):
        key, separator, value = token.partition("=")
        normalized = token.lower()
        if separator and key.lower() in {"score", "user", "mode"}:
            field = {"score": "score_id", "user": "user", "mode": "replay_mode"}[key.lower()]
            if field == "score_id" and (link := SCORE_URL_RE.fullmatch(value)):
                value = link[1]
            elif field == "replay_mode":
                value = value.lower()
            replay_options[field] = value
        elif link := SCORE_URL_RE.fullmatch(token):
            replay_options["score_id"] = link[1]
        elif normalized in {"--recent", "--best"}:
            replay_options["score_select"] = normalized[2:]
        elif normalized == "--include-fails":
            replay_options["include_fails"] = True
        else:
            remaining.append(token)
    tail = " ".join(remaining)
    allow_missing_bid = allow_missing_bid or bool(replay_options)

    bid_match = re.match(r"[^+\s]+", tail)
    if allow_missing_bid and (not bid_match or not bid_match[0].isdigit()):
        bid = None
        suffix = re.sub(r"\s+", "", tail).lower()
    elif not bid_match:
        raise ValueError("命令格式不正确，请使用 /v 查看说明")
    else:
        bid = bid_match[0]
        suffix = re.sub(r"\s+", "", tail[bid_match.end():]).lower()
    flags = {flag: flag in suffix for flag in ("--no-cache", "--full", "--bg")}
    for flag in flags:
        suffix = suffix.replace(flag, "")

    markers = list(re.finditer(r"-?(?:time|t|gap|g)=", suffix))
    mod_part = suffix[:markers[0].start()] if markers else suffix
    mods = tuple(mod_part.removeprefix("+").split("+")) if mod_part else ()
    params = {}
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(suffix)
        key = "time" if marker[0].lstrip("-") in {"t=", "time="} else "gap"
        params[key] = suffix[marker.end():end]

    times = tuple(params["time"].split("+")) if "time" in params else ()
    duration = None
    gif_duration = None
    is_range = fmt == "mp4" or profile in {"vgc", "vgcl"} or (
        (convert is not None or "replay_mode" in replay_options) and fmt in {None, "png"}
    )
    if is_range and len(times) == 2:
        # Arithmetic converts chat end-times to CLI durations, without checking
        # sign/order. If values aren't numeric, pass them verbatim to the CLI.
        try:
            duration = float(times[1]) - float(times[0])
        except ValueError:
            pass
        else:
            times = (times[0],)
            if profile in {"vgc", "vgcl"}:
                gif_duration = duration * 1000
                try:
                    gif_duration = round(gif_duration)
                except (ValueError, OverflowError):
                    pass
                duration = None
    elif "time" not in params and fmt == "mp4" and not flags["--full"]:
        times, duration = ("preview",), 30.0

    return PreviewRequest(
        bid=bid, fmt=fmt, convert=convert, mods=mods, time_points=times,
        duration_time=duration, taiko_gap=params.get("gap"),
        no_cache=flags["--no-cache"], bg=flags["--bg"],
        full_video=flags["--full"], config_profile=profile,
        gif_duration_ms=gif_duration,
        **replay_options,
    )
