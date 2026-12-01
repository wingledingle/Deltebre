"""robots.txt support following RFC 9309 (the standard Google and Bing implement).

Python's urllib.robotparser is not used because it keeps only the first `User-agent: *` group
and doesn't understand `*` / `$` wildcards in paths, so it gives wrong answers on many real sites.
"""
from __future__ import annotations

import re
import threading
from urllib.parse import urlparse, unquote

PRODUCT = "denvereventsbot"     # matched case-insensitively against User-agent lines


class Robots:
    def __init__(self, text: str, product: str = PRODUCT):
        self.rules: list[tuple[bool, str]] = []    # (allow, pattern)
        self.crawl_delay: float | None = None
        groups: list[tuple[set[str], list[tuple[bool, str]], float | None]] = []
        agents: set[str] = set()
        rules: list[tuple[bool, str]] = []
        delay = None
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, val = (x.strip() for x in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if not last_was_agent and (agents or rules):
                    groups.append((agents, rules, delay))
                    agents, rules, delay = set(), [], None
                agents.add(val.lower())
                last_was_agent = True
                continue
            last_was_agent = False
            if key in ("allow", "disallow"):
                if val or key == "allow":
                    rules.append((key == "allow", val))
            elif key == "crawl-delay":
                try:
                    delay = float(val)
                except ValueError:
                    pass
        if agents or rules:
            groups.append((agents, rules, delay))
        # Use every group naming our product; if none, merge every "*" group (RFC 9309 §2.2.1)
        def token(a: str) -> str:   # "DenverEventsBot/1.0" -> "denvereventsbot"
            return re.split(r"[/\s]", a.strip(), maxsplit=1)[0].lower()
        mine = [g for g in groups if any(a != "*" and a and token(a) == product for a in g[0])]
        chosen = mine or [g for g in groups if "*" in g[0]]
        for _, r, d in chosen:
            self.rules.extend(r)
            if d is not None:
                self.crawl_delay = max(self.crawl_delay or 0, d)

    @staticmethod
    def _match(pattern: str, path: str) -> bool:
        if not pattern:
            return False
        anchored = pattern.endswith("$")
        p = pattern[:-1] if anchored else pattern
        rx = "^" + ".*".join(re.escape(unquote(part)) for part in p.split("*")) + ("$" if anchored else "")
        return re.match(rx, path) is not None

    def allowed(self, url: str) -> bool:
        u = urlparse(url)
        path = unquote(u.path or "/") + (f"?{unquote(u.query)}" if u.query else "")
        if path == "/robots.txt":
            return True
        best_len, best_allow = -1, True
        for allow, pat in self.rules:
            if self._match(pat, path):
                n = len(pat)
                # longest match wins; on a tie, allow wins
                if n > best_len or (n == best_len and allow):
                    best_len, best_allow = n, allow
        return best_allow


class RobotsCache:
    """One parsed robots.txt per host. 4xx means "no rules"; 5xx or network errors mean "disallow" (RFC 9309)."""

    def __init__(self, fetch):
        self._fetch = fetch          # callable(url) -> (status, text)
        self._cache: dict[str, Robots] = {}
        self._lock = threading.Lock()

    def get(self, url: str) -> Robots:
        u = urlparse(url)
        host = f"{u.scheme}://{u.netloc}"
        with self._lock:
            if host in self._cache:
                return self._cache[host]
        try:
            status, text = self._fetch(host + "/robots.txt")
            if 200 <= status < 300:
                rb = Robots(text)
            elif 400 <= status < 500:
                rb = Robots("")
            else:
                rb = Robots("User-agent: *\nDisallow: /")
        except Exception:  # noqa: BLE001 - unreachable robots.txt: be conservative
            rb = Robots("User-agent: *\nDisallow: /")
        with self._lock:
            self._cache[host] = rb
        return rb

    def allowed(self, url: str) -> bool:
        return self.get(url).allowed(url)
