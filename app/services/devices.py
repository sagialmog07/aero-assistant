"""A short description of a device from the browser's self-description (`User-Agent`).

For display only. The browser chooses that text, so nothing is decided by it.
"""

from dataclasses import dataclass

# Checked in order, because most browsers also claim to be the ones listed after them:
# Edge and Opera say "Chrome", and Chrome says "Safari".
_BROWSERS = (
    ("Edg", "Edge"),
    ("OPR/", "Opera"),
    ("SamsungBrowser", "Samsung Internet"),
    ("Firefox", "Firefox"),
    ("FxiOS", "Firefox"),
    ("Chrome", "Chrome"),
    ("CriOS", "Chrome"),
    ("Safari", "Safari"),
)
# iPhones also say "Mac OS X", and Android phones also say "Linux".
_SYSTEMS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Mac OS X", "Mac"),
    ("Linux", "Linux"),
)


@dataclass(frozen=True)
class Device:
    browser: str | None  # None when not recognised; the screen shows "unknown"
    system: str | None


def _first_match(user_agent: str, names: tuple[tuple[str, str], ...]) -> str | None:
    return next((name for mark, name in names if mark in user_agent), None)


def describe(user_agent: str | None) -> Device:
    text = user_agent or ""
    return Device(browser=_first_match(text, _BROWSERS), system=_first_match(text, _SYSTEMS))
