"""Load and check the TOML configuration that describes the target form."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

FIELD_TYPES = {"text", "select", "checkbox", "date"}


class ConfigError(Exception):
    """The configuration file is missing or wrong."""


@dataclass(frozen=True)
class FieldSpec:
    column: str                      # spreadsheet column header
    selector: str                    # CSS selector of the form control
    type: str = "text"               # text | select | checkbox | date
    required: bool = False
    pattern: str | None = None       # regex the value must match
    message: str | None = None       # friendly text when the pattern fails
    choices: tuple[str, ...] = ()    # allowed values (select fields)
    zfill: int = 0                   # restore leading zeros Excel dropped


@dataclass(frozen=True)
class PortalSpec:
    url: str
    submit_selector: str
    success_selector: str
    error_selector: str
    reference_selector: str | None = None
    timeout_ms: int = 8000
    nav_retries: int = 2
    fill_attempts: int = 2             # tries per row BEFORE submit is pressed (safe to repeat)
    load_timeout_ms: int | None = None  # wait for the form to appear (default: 3 x timeout_ms)


@dataclass(frozen=True)
class Config:
    portal: PortalSpec
    fields: tuple[FieldSpec, ...]
    sheet: str | None = None


def load_config(path: str | Path) -> Config:
    path = Path(path)
    try:
        with path.open("rb") as fh:
            raw = tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(f"Config file not found: {path}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Config file is not valid TOML: {exc}") from None

    portal_raw = raw.get("portal")
    if not isinstance(portal_raw, dict):
        raise ConfigError("Config needs a [portal] section")
    for key in ("url", "submit_selector", "success_selector", "error_selector"):
        if not portal_raw.get(key):
            raise ConfigError(f"[portal] is missing '{key}'")
    portal = PortalSpec(
        url=portal_raw["url"],
        submit_selector=portal_raw["submit_selector"],
        success_selector=portal_raw["success_selector"],
        error_selector=portal_raw["error_selector"],
        reference_selector=portal_raw.get("reference_selector"),
        timeout_ms=int(portal_raw.get("timeout_ms", 8000)),
        nav_retries=int(portal_raw.get("nav_retries", 2)),
        fill_attempts=max(1, int(portal_raw.get("fill_attempts", 2))),
        load_timeout_ms=(int(portal_raw["load_timeout_ms"]) if portal_raw.get("load_timeout_ms") else None),
    )

    fields_raw = raw.get("fields")
    if not isinstance(fields_raw, list) or not fields_raw:
        raise ConfigError("Config needs at least one [[fields]] entry")

    fields: list[FieldSpec] = []
    for i, item in enumerate(fields_raw, start=1):
        for key in ("column", "selector"):
            if not item.get(key):
                raise ConfigError(f"[[fields]] entry {i} is missing '{key}'")
        ftype = item.get("type", "text")
        if ftype not in FIELD_TYPES:
            raise ConfigError(
                f"Field '{item['column']}': type must be one of {sorted(FIELD_TYPES)}"
            )
        pattern = item.get("pattern")
        if pattern:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ConfigError(
                    f"Field '{item['column']}': bad regex pattern ({exc})"
                ) from None
        fields.append(
            FieldSpec(
                column=item["column"],
                selector=item["selector"],
                type=ftype,
                required=bool(item.get("required", False)),
                pattern=pattern,
                message=item.get("message"),
                choices=tuple(item.get("choices", ())),
                zfill=int(item.get("zfill", 0)),
            )
        )

    columns = [f.column.strip().lower() for f in fields]
    if len(columns) != len(set(columns)):
        raise ConfigError("Each spreadsheet column may only be mapped once")

    return Config(portal=portal, fields=tuple(fields), sheet=raw.get("sheet"))
