import asyncio

import httpx

from app.analyzer import privacy


def run(html, cookies=None):
    def handler(req):
        headers = [("set-cookie", c) for c in (cookies or [])]
        return httpx.Response(200, text=html, headers=headers)

    return handler


def checks(result):
    return {c.name: c for c in result.checks}


def analyze(mock_http, html, cookies=None):
    mock_http(run(html, cookies))
    return asyncio.run(privacy.analyze("https://example.com"))


def test_clean_site_with_legal_links(mock_http):
    r = analyze(mock_http, '<body><p>Hallo</p><a href="/impressum">Impressum</a><a href="/datenschutz">Datenschutz</a></body>')
    c = checks(r)
    assert r.score == 100
    assert c["Tracking & Werbung"].status == "pass"
    assert c["Einwilligung (Cookie-Banner)"].status == "info"


def test_missing_legal_links_fail(mock_http):
    r = analyze(mock_http, "<body><p>Hallo</p></body>")
    c = checks(r)
    assert c["Impressum-Link"].status == "fail"
    assert c["Datenschutzerklärung-Link"].status == "fail"


def test_tracker_without_consent_fails(mock_http):
    html = ('<head><script src="https://www.googletagmanager.com/gtag/js?id=G-1"></script></head>'
            '<body><a href="/impressum">Impressum</a><a href="/datenschutz">Datenschutz</a></body>')
    r = analyze(mock_http, html)
    c = checks(r)
    assert c["Tracking & Werbung"].status == "warning"
    assert "Google Tag Manager" in c["Tracking & Werbung"].value
    assert c["Einwilligung (Cookie-Banner)"].status == "fail"
    assert "Google Tag Manager" in r.third_party_services


def test_tracker_with_cmp_passes_consent(mock_http):
    html = ('<head><script src="https://consent.cookiebot.com/uc.js"></script>'
            '<script src="https://connect.facebook.net/en_US/fbevents.js"></script></head>'
            '<body><a href="/impressum">Impressum</a><a href="/datenschutz">Datenschutz</a></body>')
    c = checks(analyze(mock_http, html))
    assert c["Einwilligung (Cookie-Banner)"].status == "pass"
    assert "Cookiebot" in c["Einwilligung (Cookie-Banner)"].value


def test_plain_social_link_is_not_a_tracker(mock_http):
    html = '<body><a href="https://www.facebook.com/firma">Facebook</a><a href="/impressum">Impressum</a><a href="/datenschutz">Datenschutz</a></body>'
    assert checks(analyze(mock_http, html))["Tracking & Werbung"].status == "pass"


def test_google_fonts_flagged(mock_http):
    html = '<head><link rel="stylesheet" href="https://fonts.googleapis.com/css?family=Roboto"></head><body></body>'
    assert checks(analyze(mock_http, html))["Externe Drittanbieter-Inhalte"].status == "warning"


def test_cockpit_legal_gated_maps_and_data_attribute_links(mock_http):
    """Muster von fewo-seidler.de: Consent per Cockpit Legal, Karte erst nach Klick, Rechtslinks auch als data-cc-*."""
    html = ('<body><div id="mapEmbed" data-service="Google Maps" data-id="https://www.google.com/maps?q=1,2&output=embed"></div>'
            '<a href="impressum.html">Impressum</a><a href="datenschutz.html">Datenschutz</a>'
            '<a href="#" data-cc="c-settings">Cookie-Einstellungen</a>'
            '<script src="https://app.cockpit.legal/static/cookieconsent-v2.js?tools=Google%20Maps" data-cc-tools="Google Maps"></script></body>')
    r = analyze(mock_http, html)
    c = checks(r)
    assert c["Externe Drittanbieter-Inhalte"].status == "pass"
    assert "Google Maps" in c["Externe Drittanbieter-Inhalte"].value
    assert c["Einwilligung (Cookie-Banner)"].status == "pass"
    assert "Cockpit Legal" in c["Einwilligung (Cookie-Banner)"].value
    assert r.score == 100


def test_legal_links_only_declared_on_consent_script(mock_http):
    html = '<body><script src="https://app.cockpit.legal/x.js" data-cc-privacy="https://example.com/datenschutz.html" data-cc-imprint="https://example.com/impressum.html"></script></body>'
    c = checks(analyze(mock_http, html))
    assert c["Impressum-Link"].status == "pass"
    assert c["Datenschutzerklärung-Link"].status == "pass"


def test_cookies_listed_as_info(mock_http):
    c = checks(analyze(mock_http, "<body></body>", cookies=["sid=1; Path=/", "_ga=2"]))
    assert c["Cookies beim ersten Aufruf"].status == "info"
    assert "sid" in c["Cookies beim ersten Aufruf"].value


def test_fetch_error_returns_error_result(mock_http):
    mock_http(lambda req: (_ for _ in ()).throw(httpx.ConnectError("boom")))
    r = asyncio.run(privacy.analyze("https://example.com"))
    assert r.error and r.score == 0


def test_sourcepoint_and_snigel_detected(mock_http):
    legal = '<a href="/impressum">Impressum</a><a href="/datenschutz">Datenschutz</a>'
    sp = f'<head><script src="https://www.googletagmanager.com/gtm.js"></script></head><body>{legal}<div id="sp_message_container_1"></div></body>'
    assert "Sourcepoint" in checks(analyze(mock_http, sp))["Einwilligung (Cookie-Banner)"].value
    sn = f'<head><script src="https://www.googletagmanager.com/gtm.js"></script><script>window.FAST_CMP_QUEUE=[]</script></head><body>{legal}</body>'
    assert checks(analyze(mock_http, sn))["Einwilligung (Cookie-Banner)"].status == "pass"
