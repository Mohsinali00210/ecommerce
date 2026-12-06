"""Small user-agent parser: device type, browser and operating system (no extra package)."""
import re

BOT_RE = re.compile(r"bot|crawl|spider|slurp|facebookexternalhit|whatsapp|telegram|preview|monitor|curl|wget|"
                    r"python-requests|httpclient|headless|lighthouse|pingdom|uptime|feedfetcher|mediapartners|"
                    r"bingpreview|semrush|ahrefs|mj12|dotbot|petalbot|bytespider|gptbot|claudebot|applebot",
                    re.I)

BROWSERS = [  # order matters: Edge/Opera/Samsung contain "Chrome", Chrome contains "Safari"
    ("Edge", r"Edg(e|A|iOS)?/"), ("Opera", r"OPR/|Opera"), ("Samsung Internet", r"SamsungBrowser"),
    ("UC Browser", r"UCBrowser"), ("Yandex", r"YaBrowser"), ("Firefox", r"Firefox|FxiOS"),
    ("Chrome", r"Chrome|CriOS"), ("Safari", r"Safari"), ("Internet Explorer", r"MSIE|Trident/"),
]
SYSTEMS = [
    ("iOS", r"iPhone|iPad|iPod"), ("Android", r"Android"), ("Windows", r"Windows"),
    ("macOS", r"Mac OS X|Macintosh"), ("ChromeOS", r"CrOS"), ("Linux", r"Linux"),
]


def parse(ua):
    ua = ua or ""
    if not ua or BOT_RE.search(ua):
        return {"device": "bot", "browser": "Bot" if ua else "Unknown", "os": "", "is_bot": True}
    browser = next((name for name, rx in BROWSERS if re.search(rx, ua)), "Other")
    os_name = next((name for name, rx in SYSTEMS if re.search(rx, ua)), "Other")
    if re.search(r"iPad|Tablet|Tab(?!le)|Kindle|Silk|PlayBook", ua) or (os_name == "Android" and "Mobile" not in ua):
        device = "tablet"
    elif re.search(r"Mobi|iPhone|iPod|Android.*Mobile|Windows Phone|Opera Mini", ua):
        device = "mobile"
    else:
        device = "desktop"
    return {"device": device, "browser": browser, "os": os_name, "is_bot": False}
