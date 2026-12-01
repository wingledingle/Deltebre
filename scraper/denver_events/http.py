"""Polite HTTP client: retries, per-host throttling, a small on-disk cache."""
from __future__ import annotations

import hashlib
import json
import os
import random
import sqlite3
import threading
import time
from urllib.parse import urlparse

import requests

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .robots import RobotsCache


class RobotsDisallowed(Exception):
    """The site's robots.txt does not allow this URL for our crawler."""


UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0 Safari/537.36 DenverEventsBot/1.0"
)


class Http:
    def __init__(self, cache_path: str | None = None, min_interval: float = 0.25):
        self.s = requests.Session()
        retry = Retry(total=3, backoff_factor=0.8, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=("GET", "POST"), respect_retry_after_header=True)
        ad = HTTPAdapter(max_retries=retry, pool_connections=64, pool_maxsize=64)
        self.s.mount("https://", ad)
        self.s.mount("http://", ad)
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                               "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"})
        self.min_interval = min_interval
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()
        self.requests_made = 0
        self.blocked_by_robots = 0
        self.respect_robots = True
        self._host_delay: dict[str, float] = {}

        def _robots_fetch(url):
            self._throttle(url)
            r = self.s.get(url, timeout=15)
            self.requests_made += 1
            return r.status_code, r.text
        self.robots = RobotsCache(_robots_fetch)
        self.cache = None
        if cache_path:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            self.cache = sqlite3.connect(cache_path, check_same_thread=False)
            self.cache.execute("CREATE TABLE IF NOT EXISTS c (k TEXT PRIMARY KEY, t REAL, body TEXT)")
            self._cache_lock = threading.Lock()

    def _throttle(self, url: str):
        host = urlparse(url).netloc
        interval = max(self.min_interval, self._host_delay.get(host, 0))
        while True:
            with self._lock:
                now = time.monotonic()
                wait = self._last.get(host, 0) + interval - now
                if wait <= 0:
                    self._last[host] = now
                    return
            time.sleep(wait + random.random() * 0.05)

    def get(self, url: str, *, params=None, headers=None, ttl: float = 0, timeout: float = 25) -> str:
        key = None
        if self.cache and ttl:
            key = hashlib.sha1((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
            with self._cache_lock:
                row = self.cache.execute("SELECT t, body FROM c WHERE k=?", (key,)).fetchone()
            if row and time.time() - row[0] < ttl:
                return row[1]
        full = requests.Request("GET", url, params=params).prepare().url
        if self.respect_robots:
            rb = self.robots.get(full)
            if rb.crawl_delay:   # honor the site's Crawl-delay between our requests
                self._host_delay[urlparse(full).netloc] = rb.crawl_delay
            if not rb.allowed(full):
                self.blocked_by_robots += 1
                raise RobotsDisallowed(f"robots.txt disallows {full}")
        self._throttle(url)
        r = self.s.get(url, params=params, headers=headers, timeout=timeout)
        self.requests_made += 1
        if self.respect_robots and r.url != full and not self.robots.allowed(r.url):
            self.blocked_by_robots += 1     # a redirect landed somewhere robots.txt disallows: discard it
            raise RobotsDisallowed(f"redirect to robots-disallowed {r.url}")
        r.raise_for_status()
        body = r.text
        if key:
            with self._cache_lock:
                self.cache.execute("INSERT OR REPLACE INTO c VALUES (?,?,?)", (key, time.time(), body))
                self.cache.commit()
        return body

    def json(self, url: str, **kw):
        return json.loads(self.get(url, **kw))
