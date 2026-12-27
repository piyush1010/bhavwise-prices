"""Reads the government's daily wholesale prices. No AI: plain text matching and checks.

The same file is used in two places:
  on the website  app.py calls download(), parse() and check()
  on GitHub       "python prices.py wholesale.txt" saves the day's prices in a small file,
                  for hosts that cannot open the government site themselves
"""
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

URL = "https://fcainfoweb.nic.in/"
IST = timezone(timedelta(hours=5, minutes=30))

# our item id -> the name used on the government page
NAMES = {
    "rice": "Rice", "wheat": "Wheat", "atta": "Atta (Wheat)", "chana": "Gram Dal",
    "tur": "Tur/Arhar Dal", "urad": "Urad Dal", "moong": "Moong Dal", "masoor": "Masoor Dal",
    "mustard": "Mustard Oil (Packed)", "soya": "Soya Oil (Packed)", "palm": "Palm Oil (Packed)",
    "sunflower": "Sunflower Oil (Packed)", "sugar": "Sugar",
}


def today_ist():
    return datetime.now(IST).date()


class _Text(HTMLParser):
    """Turns a page into a list of visible text pieces."""

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _pieces(text):
    if "<" in text and ">" in text:
        parser = _Text()
        parser.feed(text)
        text = "\n".join(parser.parts)
    pieces = re.split(r"[\n\t|]+", text)
    return [p for p in (re.sub(r"\s+", " ", x.replace("\xa0", " ")).strip(" :*-") for x in pieces) if p]


def parse(text):
    """Return (date, {item id: price}) from the wholesale section, or (None, {})."""
    pieces = _pieces(text)
    start = next((i for i, p in enumerate(pieces) if re.search(r"average\s+wholesale\s+price", p, re.I)), None)
    if start is None:
        return None, {}
    found = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", " ".join(pieces[start:start + 6]))
    if not found:
        return None, {}
    try:
        day = date(int(found[3]), int(found[2]), int(found[1]))
    except ValueError:
        return None, {}
    body = pieces[start + 1:]
    end = next((i for i, p in enumerate(body) if re.search(r"average\s+retail\s+price", p, re.I)), len(body))
    body, prices = body[:end], {}
    number = r"(\d[\d,]*(?:\.\d+)?)"
    for item, name in NAMES.items():
        for i, piece in enumerate(body):
            hit = re.fullmatch(re.escape(name) + r"(?:\s*:?\s*" + number + r")?", piece, re.I)
            if not hit:
                continue
            value = hit[1]
            if value is None and i + 1 < len(body):
                following = re.fullmatch(number, body[i + 1])
                value = following and following[1]
            if value:
                prices[item] = float(value.replace(",", ""))
                break
    return day, prices


def check(day, prices, last, today=None):
    """Split prices into (accepted, refused). `last` is {item: (iso date, price)}."""
    today = today or today_ist()
    accepted, refused = {}, []
    if day is None or day > today:
        return accepted, sorted(prices)
    for item, price in prices.items():
        if item not in last:
            refused.append(item)
            continue
        old_day, old_price = date.fromisoformat(last[item][0]), last[item][1]
        if day <= old_day:
            continue  # nothing newer
        limit = 0.20 if (day - old_day).days > 30 else 0.10
        if abs(price / old_price - 1) > limit:
            refused.append(item)
        else:
            accepted[item] = price
    return accepted, refused


def _open(url, timeout=15):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BhavWise price reader)"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return reply.read(3_000_000).decode("utf-8", "replace")


def feed():
    """The address in feed.txt, if there is one: our own copy of the prices on GitHub."""
    file = Path(__file__).resolve().parent / "feed.txt"
    address = file.read_text("utf-8").strip() if file.exists() else ""
    return address if address.startswith("https://raw.githubusercontent.com/") else None


def download():
    """The government page, or our GitHub copy when that page cannot be opened or read."""
    try:
        text = _open(URL)
        if len(parse(text)[1]) >= 5:
            return text
    except OSError:
        if not feed():
            raise
    if feed():
        return _open(feed())
    return text


def write(path):
    """Save today's page as a short text file that parse() can read back."""
    day, found = parse(_open(URL, 40))
    if day is None or len(found) < 10:
        sys.exit(f"The page opened but only {len(found)} prices could be read. Nothing was saved.")
    file = Path(path)
    if file.exists():
        old = parse(file.read_text("utf-8"))[0]
        if old and day < old:
            sys.exit(f"The page shows {day}, older than the saved {old}. Nothing was saved.")
    lines = [f"All India Average Wholesale Price (Rs per quintal) As on {day:%d/%m/%Y}", f"Source: {URL}"]
    lines += [f"{NAMES[item]}\t{price}" for item, price in found.items()]
    file.write_text("\n".join(lines) + "\n", "utf-8")
    print(f"Saved {len(found)} prices for {day}")


if __name__ == "__main__":
    write(sys.argv[1] if len(sys.argv) > 1 else "wholesale.txt")
