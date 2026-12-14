import re
from urllib.parse import urlparse, parse_qs

from bs4 import BeautifulSoup

from ..safe_url import safe_client
from ..schemas import PrivacyResult, Check
from .html_utils import js_rendered_hint

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; WebCheckAnalyzer/1.0)",
    "Accept": "text/html,application/xhtml+xml",
}
TIMEOUT = 15.0

# Domain -> (Dienst, Kategorie). Kategorie "tracking" = Analyse/Werbung/Social-Pixel,
# "embed" = eingebundene Drittanbieter-Inhalte, die ebenfalls Besucherdaten übertragen.
TRACKER_DOMAINS: dict[str, tuple[str, str]] = {
    "google-analytics.com": ("Google Analytics", "tracking"),
    "googletagmanager.com": ("Google Tag Manager", "tracking"),
    "doubleclick.net": ("Google Ads/DoubleClick", "tracking"),
    "googleadservices.com": ("Google Ads", "tracking"),
    "googlesyndication.com": ("Google AdSense", "tracking"),
    "connect.facebook.net": ("Meta Pixel", "tracking"),
    "facebook.com/tr": ("Meta Pixel", "tracking"),
    "analytics.tiktok.com": ("TikTok Pixel", "tracking"),
    "snap.licdn.com": ("LinkedIn Insight Tag", "tracking"),
    "ads.linkedin.com": ("LinkedIn Ads", "tracking"),
    "static.ads-twitter.com": ("X/Twitter Pixel", "tracking"),
    "analytics.twitter.com": ("X/Twitter Pixel", "tracking"),
    "bat.bing.com": ("Microsoft Advertising", "tracking"),
    "clarity.ms": ("Microsoft Clarity", "tracking"),
    "hotjar.com": ("Hotjar", "tracking"),
    "static.hotjar.com": ("Hotjar", "tracking"),
    "script.hotjar.com": ("Hotjar", "tracking"),
    "matomo.cloud": ("Matomo Cloud", "tracking"),
    "plausible.io": ("Plausible", "tracking"),
    "mixpanel.com": ("Mixpanel", "tracking"),
    "segment.com": ("Segment", "tracking"),
    "cdn.segment.com": ("Segment", "tracking"),
    "pinterest.com/ct": ("Pinterest Tag", "tracking"),
    "ct.pinterest.com": ("Pinterest Tag", "tracking"),
    "criteo.com": ("Criteo", "tracking"),
    "taboola.com": ("Taboola", "tracking"),
    "outbrain.com": ("Outbrain", "tracking"),
    "hubspot.com": ("HubSpot", "tracking"),
    "hs-scripts.com": ("HubSpot", "tracking"),
    "hs-analytics.net": ("HubSpot", "tracking"),
    "fonts.googleapis.com": ("Google Fonts (extern)", "embed"),
    "fonts.gstatic.com": ("Google Fonts (extern)", "embed"),
    "youtube.com": ("YouTube", "embed"),
    "youtube-nocookie.com": ("YouTube (erweiterter Datenschutz)", "embed"),
    "youtu.be": ("YouTube", "embed"),
    "player.vimeo.com": ("Vimeo", "embed"),
    "maps.googleapis.com": ("Google Maps", "embed"),
    "maps.google.com": ("Google Maps", "embed"),
    "google.com/maps": ("Google Maps", "embed"),
    "recaptcha.net": ("Google reCAPTCHA", "embed"),
    "gstatic.com/recaptcha": ("Google reCAPTCHA", "embed"),
    "google.com/recaptcha": ("Google reCAPTCHA", "embed"),
}

# Hinweise auf eine Einwilligungslösung (Consent Management Platform)
CMP_MARKERS = {
    "cockpit.legal": "Cockpit Legal",
    "cookiebot.com": "Cookiebot",
    "usercentrics.eu": "Usercentrics",
    "usercentrics.com": "Usercentrics",
    "onetrust.com": "OneTrust",
    "cookielaw.org": "OneTrust",
    "cookiefirst.com": "CookieFirst",
    "consentmanager.net": "consentmanager",
    "cookieyes.com": "CookieYes",
    "iubenda.com": "iubenda",
    "didomi.io": "Didomi",
    "trustarc.com": "TrustArc",
    "klaro.js": "Klaro",
    "klaro-": "Klaro",
    "sp_message_container": "Sourcepoint",
    "sourcepoint": "Sourcepoint",
    "privacy-mgmt.com": "Sourcepoint",
    "consensu.org": "IAB-TCF-Consent",
    "__tcfapi": "IAB-TCF-Consent",
    "fast_cmp": "Snigel CMP",
    "snigel": "Snigel CMP",
    "cookiepro": "CookiePro",
    "axept.io": "Axeptio",
    "commandersact": "Commanders Act",
    "trustcommander": "Commanders Act",
    "data-cookieconsent": "Cookie-Banner",
    "cookiebanner": "Cookie-Banner",
    "cookie-banner": "Cookie-Banner",
    "cookie_banner": "Cookie-Banner",
    "hs-eu-cookie": "HubSpot Cookie-Banner",
    "borlabs": "Borlabs Cookie",
    "complianz": "Complianz",
    "cookie-notice": "Cookie Notice",
    "cookieconsent": "CookieConsent",
    "cmplz": "Complianz",
    "cc-window": "CookieConsent",
    "tarteaucitron": "tarteaucitron",
    "real-cookie-banner": "Real Cookie Banner",
    "moove_gdpr": "GDPR Cookie Compliance",
    "cookie-law-info": "CookieYes",
    "eu-cookie-compliance": "EU Cookie Compliance",
    "erecht24": "eRecht24",
    "cookie-script.com": "Cookie-Script",
    "cookiehub.net": "CookieHub",
    "termly.io": "Termly",
    "osano.com": "Osano",
    "data-cc-tools": "Cockpit Legal",
    "data-cc=\"c-settings\"": "Cockpit Legal",
}

_IMPRINT = re.compile(r"impressum|imprint|legal[\s_-]*notice|anbieterkennzeichnung", re.I)
_PRIVACY = re.compile(r"datenschutz|privacy|data[\s_-]*protection", re.I)


def _score(checks: list[Check]) -> int:
    scorable = [c for c in checks if c.status != "info"]
    if not scorable:
        return 100
    points = sum(2 if c.status == "pass" else 1 if c.status == "warning" else 0 for c in scorable)
    return round(points / (len(scorable) * 2) * 100)


def find_third_parties(soup: BeautifulSoup) -> dict[str, tuple[str, str]]:
    """Dienste, die per Script, iFrame, Bild oder Stylesheet geladen werden. Reine <a>-Links zählen nicht."""
    urls: list[str] = []
    for tag, attr in (("script", "src"), ("iframe", "src"), ("img", "src"), ("link", "href"), ("embed", "src")):
        for el in soup.find_all(tag, attrs={attr: True}):
            if tag == "link" and "canonical" in (el.get("rel") or []):
                continue
            urls.append(str(el[attr]).strip().lower())
    inline = " ".join(s.get_text() for s in soup.find_all("script") if not s.get("src")).lower()

    found: dict[str, tuple[str, str]] = {}
    for key, (service, category) in TRACKER_DOMAINS.items():
        for u in urls:
            host_path = u.split("//", 1)[-1]
            if host_path.startswith(key) or f".{key}" in host_path.split("?")[0] or f"/{key}" in host_path[:80] and "/" in key:
                found.setdefault(service, (service, category))
                break
        else:
            if key in inline:
                found.setdefault(service, (service, category))
    return found


def find_consent_tool(soup: BeautifulSoup, html_lower: str) -> str | None:
    """Sucht bekannte Einwilligungslösungen im gesamten HTML (Scripts, Klassen, Inline-Konfiguration)."""
    for marker, name in CMP_MARKERS.items():
        if marker in html_lower:
            return name
    return None


def find_gated_services(soup: BeautifulSoup) -> set[str]:
    """Dienste, die erst nach Einwilligung geladen werden: data-service-Platzhalter (2-Klick-Lösung)
    und die in der Consent-Lösung hinterlegten Dienste (data-cc-tools, ?tools=)."""
    names: set[str] = set()
    for el in soup.find_all(attrs={"data-service": True}):
        names.add(str(el["data-service"]).strip())
    for el in soup.find_all("script"):
        for raw in (el.get("data-cc-tools"), parse_qs(urlparse(str(el.get("src", ""))).query).get("tools", [None])[0]):
            if raw:
                names.update(t.strip() for t in str(raw).split(",") if t.strip())
    return {n for n in names if n}


def _declared_legal_links(soup: BeautifulSoup) -> dict[str, str]:
    """Impressum/Datenschutz, die nur als Attribut der Consent-Lösung hinterlegt sind (z. B. data-cc-imprint)."""
    out: dict[str, str] = {}
    for el in soup.find_all("script"):
        for attr, key in (("data-cc-imprint", "imprint"), ("data-cc-privacy", "privacy")):
            if el.get(attr):
                out[key] = str(el[attr])
    return out


def _link_matches(soup: BeautifulSoup, pattern: re.Pattern) -> str | None:
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("javascript:", "#")) and not a.get_text(strip=True):
            continue
        text = a.get_text(" ", strip=True)
        if pattern.search(text) or pattern.search(urlparse(href).path):
            return href
    return None


def evaluate(html: str, set_cookie_names: list[str]) -> tuple[list[Check], list[str]]:
    soup = BeautifulSoup(html, "lxml")
    checks: list[Check] = []

    third = find_third_parties(soup)
    gated = find_gated_services(soup)
    gated_lower = {g.lower() for g in gated}

    def is_gated(service: str) -> bool:
        base = service.lower().split(" (")[0]
        return any(base == g or base in g or g in base for g in gated_lower)

    tracking = sorted(s for s, c in third.values() if c == "tracking")
    embeds = sorted(s for s, c in third.values() if c == "embed")
    # Dienste, die laut Consent-Lösung blockiert werden, zählen als abgesichert
    ungated_tracking = [s for s in tracking if not is_gated(s)]
    ungated_embeds = [s for s in embeds if not is_gated(s)]
    gated_names = sorted(gated)

    # Tracker
    if ungated_tracking:
        checks.append(Check(
            name="Tracking & Werbung",
            status="warning",
            value=", ".join(ungated_tracking),
            recommendation=(
                "Diese Dienste übertragen Besucherdaten an Dritte und erfordern in der Regel eine vorherige Einwilligung. "
                "Laden Sie sie erst nach Zustimmung oder ersetzen Sie sie durch eine datensparsame Alternative."
            ),
        ))
    else:
        checks.append(Check(name="Tracking & Werbung", status="pass", value="Keine bekannten Tracker im HTML gefunden"))

    # Eingebettete Drittanbieter-Inhalte
    if ungated_embeds:
        checks.append(Check(
            name="Externe Drittanbieter-Inhalte",
            status="warning",
            value=", ".join(ungated_embeds),
            recommendation=(
                "Beim Laden übertragen diese Einbindungen die IP-Adresse der Besucher an Dritte. "
                "Binden Sie Schriften lokal ein und laden Sie Karten und Videos erst nach Klick (2-Klick-Lösung) oder mit erweitertem Datenschutz."
            ),
        ))
    elif gated_names or embeds:
        checks.append(Check(name="Externe Drittanbieter-Inhalte", status="pass", value=f"{', '.join(sorted(set(gated_names) | set(embeds)))}: erst nach Einwilligung geladen"))
    else:
        checks.append(Check(name="Externe Drittanbieter-Inhalte", status="pass", value="Keine Fonts, Karten oder Videos von Drittanbietern gefunden"))

    # Consent
    cmp = find_consent_tool(soup, html.lower())
    if ungated_tracking or ungated_embeds or gated_names or tracking or embeds:
        if cmp:
            settings = soup.find("a", attrs={"data-cc": True}) or soup.find("a", string=re.compile(r"cookie[- ]?einstellungen|cookie settings", re.I))
            extra = " · Widerruf über Cookie-Einstellungen möglich" if settings else ""
            checks.append(Check(
                name="Einwilligung (Cookie-Banner)",
                status="pass",
                value=f"Einwilligungslösung erkannt: {cmp}{extra}",
            ))
        else:
            checks.append(Check(
                name="Einwilligung (Cookie-Banner)",
                status="fail",
                value="Keine Einwilligungslösung erkannt",
                recommendation=(
                    "Es werden Drittanbieter-Dienste geladen, aber es ist kein Cookie-Banner erkennbar. "
                    "Setzen Sie eine Consent-Lösung ein, die diese Dienste bis zur Zustimmung blockiert."
                ),
            ))
    else:
        checks.append(Check(
            name="Einwilligung (Cookie-Banner)",
            status="info",
            value=f"Erkannt: {cmp}" if cmp else "Nicht erforderlich, keine Tracker gefunden",
        ))

    # Cookies
    if set_cookie_names:
        shown = ", ".join(set_cookie_names[:6]) + (" …" if len(set_cookie_names) > 6 else "")
        checks.append(Check(
            name="Cookies beim ersten Aufruf",
            status="info",
            value=f"{len(set_cookie_names)} gesetzt: {shown}",
            recommendation="Nicht notwendige Cookies dürfen erst nach Einwilligung gesetzt werden. Technisch notwendige Cookies sind erlaubt.",
        ))
    else:
        checks.append(Check(name="Cookies beim ersten Aufruf", status="info", value="Keine Cookies vom Server gesetzt"))

    # Impressum / Datenschutz
    declared = _declared_legal_links(soup)
    imprint = _link_matches(soup, _IMPRINT) or declared.get("imprint")
    if imprint:
        checks.append(Check(name="Impressum-Link", status="pass", value=imprint[:80]))
    else:
        checks.append(Check(
            name="Impressum-Link",
            status="fail",
            value="Nicht gefunden",
            recommendation="Geschäftsmäßige Websites benötigen ein Impressum, das von jeder Seite aus leicht erreichbar ist (§ 5 DDG). Verlinken Sie es im Footer.",
        ))

    privacy = _link_matches(soup, _PRIVACY) or declared.get("privacy")
    if privacy:
        checks.append(Check(name="Datenschutzerklärung-Link", status="pass", value=privacy[:80]))
    else:
        checks.append(Check(
            name="Datenschutzerklärung-Link",
            status="fail",
            value="Nicht gefunden",
            recommendation="Eine Datenschutzerklärung muss jederzeit erreichbar sein (Art. 13 DSGVO). Verlinken Sie sie im Footer.",
        ))

    hint = js_rendered_hint(html)
    if hint:
        checks.append(hint)

    return checks, sorted(set(tracking) | set(embeds) | set(gated_names))


async def analyze(url: str) -> PrivacyResult:
    try:
        async with safe_client(headers=HEADERS, timeout=TIMEOUT, follow_redirects=True) as client:
            resp = await client.get(url)

        cookie_names = sorted({c.split("=", 1)[0].strip() for c in resp.headers.get_list("set-cookie") if "=" in c})
        checks, services = evaluate(resp.text, cookie_names)
        return PrivacyResult(score=_score(checks), third_party_services=services, checks=checks)
    except Exception as e:
        return PrivacyResult(score=0, checks=[], error=str(e))
