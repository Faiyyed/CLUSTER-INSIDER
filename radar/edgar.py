import os
import re
import time

import requests
from dotenv import load_dotenv

load_dotenv()  # reads your .env file

USER_AGENT = os.getenv("SEC_USER_AGENT")
if not USER_AGENT:
    raise RuntimeError("SEC_USER_AGENT is missing. Add it to your .env file.")

HEADERS = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"}
RETRY_STATUS = {429, 500, 502, 503, 504}  # throttled or SEC server trouble: worth retrying
_last_request = 0.0


def get(url, attempts=4):
    """GET a URL politely (~8 requests/second max). Retries throttling, server errors
    and network blips with growing pauses (2s, 4s, 8s). Other errors (like 404) raise."""
    global _last_request
    response = None
    for attempt in range(1, attempts + 1):
        wait = 0.12 - (time.time() - _last_request)
        if wait > 0:
            time.sleep(wait)
        try:
            response = requests.get(url, headers=HEADERS, timeout=30)
        except (requests.ConnectionError, requests.Timeout):
            response = None
        _last_request = time.time()

        if response is not None and response.status_code not in RETRY_STATUS:
            response.raise_for_status()  # raises for 404, 403, ...
            return response
        if attempt < attempts:
            pause = 2 ** attempt
            print(f"    (SEC busy or connection blip, retrying in {pause}s ...)")
            time.sleep(pause)

    if response is not None:
        response.raise_for_status()
    raise requests.ConnectionError(f"Could not reach {url} after {attempts} attempts")


def accession_from_url(url):
    """'.../0001234567-26-000001.txt' -> '0001234567-26-000001'"""
    return url.rsplit("/", 1)[-1].removesuffix(".txt")


def form4_filings_for_day(day):
    """Every Form 4 filed on `day`, as {accession_no: [url, url, ...]}.

    The index lists each filing once per filer (the company AND each insider),
    each under a different folder. Same filing, so we group them by accession
    number and keep the extra URLs as backups."""
    quarter = (day.month - 1) // 3 + 1
    index_url = (
        f"https://www.sec.gov/Archives/edgar/daily-index/"
        f"{day.year}/QTR{quarter}/form.{day:%Y%m%d}.idx"
    )
    text = get(index_url).text

    filings = {}
    for line in text.splitlines():
        if line.startswith("4 "):  # form type "4" (skips "4/A" amendments)
            url = "https://www.sec.gov/Archives/" + line.split()[-1]
            filings.setdefault(accession_from_url(url), []).append(url)
    return filings


def form4_urls_for_day(day):
    """One URL per Form 4 filed on `day` (used by explore_day.py)."""
    return [urls[0] for urls in form4_filings_for_day(day).values()]


_XML_BLOCK = re.compile(rb"<XML>(.*?)</XML>", re.S)


def download_form4(urls):
    """Try each URL for one filing until one works. Returns (xml_bytes, url_used),
    or (None, None) if the filing isn't at any of them (404 everywhere)."""
    if isinstance(urls, str):
        urls = [urls]
    for url in urls:
        try:
            raw = get(url).content
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                continue  # listed in the index but not at this address: try the next one
            raise
        match = _XML_BLOCK.search(raw)
        return (match.group(1).strip() if match else None), url
    return None, None


def download_form4_xml(urls):
    """Just the XML of one filing, or None."""
    return download_form4(urls)[0]



