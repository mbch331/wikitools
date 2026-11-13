from datetime import datetime
from urllib.parse import parse_qs, unquote, urlencode, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

DPG_DOMAIN_MAP = {
    "tubantia.nl": "[[De Twentsche Courant Tubantia|Tubantia]]",
    "ad.nl": "[[Algemeen Dagblad]]",
    "bd.nl": "[[Brabants Dagblad]]",
    "ed.nl": "[[Eindhovens Dagblad]]",
    "destentor.nl": "[[De Stentor]]",
    "pzc.nl": "[[Provinciale Zeeuwse Courant|PZC]]",
    "gelderlander.nl": "[[De Gelderlander]]",
    "parool.nl": "[[Het Parool]]",
    "trouw.nl": "[[Trouw (krant)|Trouw]]",
    "volkskrant.nl": "[[de Volkskrant]]",
    "hln.be": "[[Het Laatste Nieuws]]",
    "demorgen.be": "[[De Morgen]]",
    "humo.be": "[[Humo]]",
    "nu.nl": "[[NU.nl]]",
    "rtl.nl": "[[RTL (Nederland)|RTL]]",
}

STRIP_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "referer",
    "referrer",
}


def normalize_date(date_string: str | None) -> str:
    if not date_string:
        return ""
    try:
        dt = datetime.fromisoformat(date_string.replace("Z", ""))
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return ""


def strip_tracking_params(url: str) -> str:
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    cleaned = {k: v for k, v in query.items() if k.lower() not in STRIP_PARAMS}
    new_query = urlencode(cleaned, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def get_wiki_newspaper_name(url: str) -> str:
    domain = get_domain(url)
    return DPG_DOMAIN_MAP.get(domain, f"[[{domain}]]")


def get_domain(url: str) -> str:
    return urlparse(url).netloc.lower().replace("www.", "")


def extract_original_url(myprivacy_url: str) -> str:
    parsed = urlparse(myprivacy_url)
    query = parse_qs(parsed.query)

    if "callbackUrl" not in query and get_domain(myprivacy_url) not in DPG_DOMAIN_MAP:
        raise ValueError("Geen callbackUrl gevonden")

    if "callbackUrl" in query:
        callback_url = unquote(query["callbackUrl"][0])
        callback_parsed = urlparse(callback_url)
        callback_query = parse_qs(callback_parsed.query)

        if "redirectUri" not in callback_query:
            raise ValueError("Geen redirectUri gevonden")

        redirect_uri = unquote(callback_query["redirectUri"][0])
        base_url = f"{callback_parsed.scheme}://{callback_parsed.netloc}"
    else:
        redirect_uri = myprivacy_url
        base_url = ""

    return base_url + redirect_uri


def get_str_attr(tag: object, attr: str) -> str | None:
    value = getattr(tag, "get", lambda _: None)(attr)
    return value if isinstance(value, str) else None


def extract_article_metadata(article_url: str) -> dict:
    headers = {
        "User-Agent": "curl/8.0.1",
        "Accept": "*/*",
    }

    try:
        response = requests.get(article_url, headers=headers, timeout=10)
        response.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError(f"Fout bij ophalen artikel: {e}")

    soup = BeautifulSoup(response.text, "html.parser")

    metadata = {
        "url": article_url,
        "krant": get_wiki_newspaper_name(article_url),
        "titel": "",
        "auteur": "",
        "datum": "",
    }

    title_tag = soup.find("meta", property="og:title")
    if title_tag and (content := get_str_attr(title_tag, "content")):
        metadata["titel"] = content
    else:
        meta_title = soup.find("meta", attrs={"name": "title"})
        if meta_title and (content := get_str_attr(meta_title, "content")):
            metadata["titel"] = content
        elif soup.title:
            metadata["titel"] = soup.title.string or ""

    author_tag = soup.find("meta", attrs={"name": "author"})
    if author_tag and (content := get_str_attr(author_tag, "content")):
        metadata["auteur"] = remove_prefix(content, "door ")
    else:
        author_div = soup.find(None, attrs={"data-content-type": "AUTHOR"})
        if author_div and (text := author_div.get_text(strip=True)):
            metadata["auteur"] = remove_prefix(text, "door ")

    date_tag = soup.find("meta", property="article:published_time")
    if date_tag and (content := get_str_attr(date_tag, "content")):
        metadata["datum"] = normalize_date(content)

    return metadata


def remove_prefix(text: str, prefix: str | list[str]) -> str:
    if isinstance(prefix, list):
        for p in prefix:
            if text.startswith(p):
                return text[len(p) :]
        return text
    if text.startswith(prefix):
        return text[len(prefix) :]
    return text


if __name__ == "__main__":
    url = input("Plak de myprivacy URL: ").strip()

    try:
        article_url = strip_tracking_params(extract_original_url(url))

        data = extract_article_metadata(article_url)

        print("\n--- Velden voor Wikipedia Citeer web/nieuws ---\n")
        print(f"URL     {data['url']}")
        print(f"Titel   {data['titel']}")
        print(f"Auteur  {data['auteur']}")
        print(f"Datum   {data['datum']}")
        print(f"Werk    {data['krant']}")

    except Exception as e:
        print("Fout:", e)
