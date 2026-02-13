from __future__ import annotations

import time
from typing import Any

import requests

API_URL = "https://nl.wikipedia.org/w/api.php"


class WikiClient:
    def __init__(self, rate_limit_seconds: float = 1.0, max_retries: int = 3) -> None:
        self.session = requests.Session()
        ua_name = "mbch331"
        user_agent = f"{ua_name}/hulpcat-fixer (https://nl.wikipedia.org/wiki/Gebruiker:{ua_name})"
        self.session.headers.update({"User-Agent": user_agent})
        self.rate_limit_seconds = rate_limit_seconds
        self.max_retries = max_retries

    def _request(self, method: str, **kwargs: Any) -> requests.Response:
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                r = self.session.request(method, API_URL, timeout=30, **kwargs)
                r.raise_for_status()
                time.sleep(self.rate_limit_seconds)
                return r
            except Exception as e:
                last_error = e
                time.sleep(2**attempt)
        raise RuntimeError(
            f"Request failed after {self.max_retries} retries: {last_error}"
        )

    def login(self, username: str, password: str) -> None:
        # login token ophalen
        r = self._request(
            "GET",
            params={
                "action": "query",
                "meta": "tokens",
                "type": "login",
                "format": "json",
            },
        )
        login_token = r.json()["query"]["tokens"]["logintoken"]

        r2 = self._request(
            "POST",
            data={
                "action": "login",
                "lgname": username,
                "lgpassword": password,
                "lgtoken": login_token,
                "format": "json",
            },
        )
        result = r2.json()["login"]["result"]
        if result != "Success":
            raise RuntimeError(f"Login mislukt: {result}")

    def get_csrf_token(self) -> str:
        r = self._request(
            "GET", params={"action": "query", "meta": "tokens", "format": "json"}
        )
        return r.json()["query"]["tokens"]["csrftoken"]

    def get_page(self, title: str) -> str:
        r = self._request(
            "GET",
            params={
                "action": "query",
                "prop": "revisions",
                "rvprop": "content",
                "rvslots": "main",
                "format": "json",
                "titles": title,
            },
        )
        pages = r.json()["query"]["pages"]
        page = next(iter(pages.values()))
        if "revisions" not in page:
            raise RuntimeError(f"Pagina '{title}' bestaat niet of is leeg")
        return page["revisions"][0]["slots"]["main"]["*"]

    def save_page(self, title: str, text: str, summary: str) -> None:
        csrf_token = self.get_csrf_token()
        r = self._request(
            "POST",
            data={
                "action": "edit",
                "title": title,
                "text": text,
                "summary": summary,
                "token": csrf_token,
                "format": "json",
            },
        )
        if r.json().get("edit", {}).get("result") != "Success":
            raise RuntimeError(f"Opslaan mislukt: {r.json()}")
