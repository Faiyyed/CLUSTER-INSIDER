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
_last_request = 0.0


def get(url):
    """GET a URL politely: at most ~8 requests per second (SEC limit is 10)."""
    global _last_request
    wait = 0.12 - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    response = requests.get(url, headers=HEADERS, timeout=30)
    _last_request = time.time()
    response.raise_for_status()
    return response


def form4_urls_for_day(day):
    """Return the URLs of every Form 4 filed on `day` (a datetime.date)."""
    quarter = (day.month - 1) // 3 + 1
    index_url = (
        f"https://www.sec.gov/Archives/edgar/daily-index/"
        f"{day.year}/QTR{quarter}/form.{day:%Y%m%d}.idx"
    )
    text = get(index_url).text

    urls, seen = [], set()
    for line in text.splitlines():
        if line.startswith("4 "):            # form type "4" (skips "4/A" amendments)
            path = line.split()[-1]          # e.g. edgar/data/12345/0001234567-26-000001.txt
            if path not in seen:             # the same filing is listed once per filer
                seen.add(path)
                urls.append("https://www.sec.gov/Archives/" + path)
    return urls


_XML_BLOCK = re.compile(rb"<XML>(.*?)</XML>", re.S)


def download_form4_xml(url):
    """Download one filing and return just the Form 4 XML part (bytes)."""
    raw = get(url).content
    match = _XML_BLOCK.search(raw)
    return match.group(1).strip() if match else None


def accession_from_url(url):
    """'.../0001234567-26-000001.txt' -> '0001234567-26-000001'"""
    return url.rsplit("/", 1)[-1].removesuffix(".txt")

