"""A small SEC client that stays inside the SEC's fair-access limit (10 requests a second)."""
import time

import requests

from config import SEC_USER_AGENT

MIN_GAP_SECONDS = 0.15  # about 6-7 requests a second, safely under the limit of 10


class SecClient:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"})
        self._last = 0.0

    def get(self, url, retries=4, timeout=60):
        for attempt in range(retries):
            wait = MIN_GAP_SECONDS - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            resp = self.session.get(url, timeout=timeout)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)  # back off, then retry
                continue
            resp.raise_for_status()
        resp.raise_for_status()
        return resp

    def get_json(self, url):
        return self.get(url).json()

    def company_facts(self, cik):
        """Every tagged figure a company has filed, from the SEC's structured data API."""
        return self.get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
