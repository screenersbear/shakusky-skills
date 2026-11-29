"""Loads the thresholds from the settings file, filling any gaps from the defaults."""

import shutil
import tomllib
from pathlib import Path
from types import SimpleNamespace

DEFAULTS_FILE = Path(__file__).with_name("default_settings.toml")
USER_DIR = Path.home() / "Pictures" / "Cull Assist"
USER_SETTINGS = USER_DIR / "settings.toml"

# Settings that change the measurements themselves (the rest only change the verdicts).
MEASUREMENT_KEYS = [("faces", "min_confidence"), ("faces", "detect_size")]


def read_toml(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def merge(defaults, user):
    """Overlay the user's values on the defaults. Returns (merged dict, warnings)."""
    merged, warnings = {}, []
    for section, values in defaults.items():
        merged[section] = dict(values)
        given = user.get(section, {})
        if not isinstance(given, dict):
            warnings.append(f"[{section}] should be a section; ignored")
            continue
        for key, value in given.items():
            if key not in values:
                warnings.append(f"Unknown setting [{section}] {key}; ignored")
                continue
            default = values[key]
            if isinstance(default, float) and type(value) is int:
                value = float(value)
            if type(value) is not type(default):
                warnings.append(f"[{section}] {key} should be a number like {default}; using {default}")
                continue
            merged[section][key] = value
    for section in user:
        if section not in defaults:
            warnings.append(f"Unknown section [{section}]; ignored")
    return merged, warnings


def to_namespace(merged):
    return SimpleNamespace(**{name: SimpleNamespace(**values) for name, values in merged.items()})


def load(path=None):
    """Returns (settings, warnings). Settings read like settings.focus.eye_reject_below."""
    defaults = read_toml(DEFAULTS_FILE)
    path = Path(path) if path else USER_SETTINGS
    user = read_toml(path) if path.exists() else {}
    merged, warnings = merge(defaults, user)
    return to_namespace(merged), warnings


def measurement_signature(settings):
    """A short text that changes whenever a setting that affects measurements changes."""
    return ",".join(f"{getattr(getattr(settings, s), k)}" for s, k in MEASUREMENT_KEYS)


def ensure_user_settings():
    """Put a copy of the defaults in ~/Pictures/Cull Assist the first time. Never overwrites."""
    USER_DIR.mkdir(parents=True, exist_ok=True)
    if not USER_SETTINGS.exists():
        shutil.copyfile(DEFAULTS_FILE, USER_SETTINGS)
    return USER_SETTINGS
