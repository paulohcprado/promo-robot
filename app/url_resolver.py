from __future__ import annotations

import html
import logging
import re
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlparse, urlunparse

import httpx

logger = logging.getLogger(__name__)

# Domínios que são encurtadores, agregadores ou redes de afiliados que precisam ser resolvidos
REDIRECTOR_DOMAINS = (
    "promobit.com.br",
    "promoby.me",
    "pelando.com.br",
    "gatry.com",
    "amzn.to",
    "a.co",
    "meli.la",
    "shope.ee",
    "s.shopee.",
    "shp.ee",
    "bit.ly",
    "tinyurl.com",
    "tidd.ly",
    "awin1.com",
    "zenaps.com",
    "lomadee.com",
    "rstyle.me",
    "divulgador.magalu.com",
    "magalu.vc",
    "mglu.io",
    "s.click.aliexpress.com",
    "cutt.ly",
    "is.gd",
    "rb.gy",
    "shorturl.at",
    "bityli.com",
    "encurtador.com.br",
    "click.linksynergy.com",
    "go.redirectingat.com",
    "ad.admitad.com",
    "fas.st",
    "t.co",
    "goo.gl",
    "ow.ly",
    "rebrand.ly",
    "short.cm",
    "l.instagram.com",
    "l.facebook.com",
    "prf.hn",
    "dpbolvw.net",
    "tkqlhce.com",
    "kqzyfj.com",
    "jdoqocy.com",
    "anrdoezrs.net",
    "compre.vc",
    "oferta.vc",
    "ofertas.vc",
    "meulink.",
)

# Parâmetros de query que costumam carregar a URL real de destino em redes de afiliados
UNWRAP_QUERY_KEYS = ("ued", "murl", "ulp", "url", "u", "target", "redirect", "dest", "redir", "to", "link")

# Parâmetros de rastreamento / afiliado para remover da URL final do produto
TRACKING_EXACT_KEYS = {
    "tag",
    "linkcode",
    "linkid",
    "camp",
    "creative",
    "creativeasin",
    "ascsubtag",
    "ref",
    "ref_",
    "psc",
    "th",
    "smid",
    "dib",
    "dib_tag",
    "qid",
    "sr",
    "crid",
    "sprefix",
    "sp_csd",
    "content-id",
    "gclid",
    "gbraid",
    "wbraid",
    "fbclid",
    "yclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "clickid",
    "awc",
    "zanpid",
    "source",
    "sid",
    "tracking_id",
    "campid",
    "mkevt",
    "mkcid",
    "mkrid",
    "toolid",
    "customid",
    "irgwc",
    "af",
    "aff",
    "affiliate",
    "af_id",
    "aff_id",
    "aff_fcid",
    "aff_fsk",
    "aff_platform",
    "aff_trace_key",
    "terminal_id",
    "sk",
    "pdp_filters",
    "deal_print_id",
    "position",
    "search_layout",
    "type",
    "tracking_id",
    "is_advertising",
    "ad_domain",
    "ad_position",
    "ad_click_id",
    "c_id",
    "c_uid",
    "seller_id",
    "utm",
    "origin",
    "ch",
    "parceiro",
    "epar",
    "seller",
    "offer_id",
}

TRACKING_PREFIXES = (
    "utm_",
    "gad_",
    "pd_rd_",
    "pf_rd_",
    "matt_",
    "aff_",
    "af_",
    "subid",
    "partner",
    "hsa_",
    "__mk_",
    "polycard_",
)

AMAZON_ASIN_RE = re.compile(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:[/?#]|$)", re.IGNORECASE)
META_REFRESH_RE = re.compile(
    r'<meta[^>]+http-equiv=["\']?refresh["\']?[^>]+content=["\'][^"\']*url=([^"\'>\s]+)',
    re.IGNORECASE,
)
PROMOBIT_CLICK_RE = re.compile(
    r'<a[^>]+href=["\'](https?://[^"\']+)["\'][^>]*>\s*clique\s+aqui',
    re.IGNORECASE,
)
JS_LOCATION_RE = re.compile(
    r'(?:window\.)?location(?:\.href)?\s*=\s*["\'](https?://[^"\']+)["\']',
    re.IGNORECASE,
)

_URL_CACHE: dict[str, str] = {}
_CACHE_MAX = 2000


def is_redirector_url(url: str) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    host = parsed.netloc.lower().replace("www.", "")
    path = parsed.path.lower()
    if any(dom in host for dom in REDIRECTOR_DOMAINS):
        return True
    if "mercadolivre.com" in host and (path.startswith("/sec/") or path.startswith("/social/")):
        return True
    return False


def unwrap_affiliate_query(url: str) -> str:
    """Se a URL for uma rede de afiliados com o destino na query string (ex: awin1?ued=...), extrai o destino."""
    current = url
    for _ in range(3):
        parsed = urlparse(current)
        if not parsed.query:
            break
        found_nested = None
        for key, val in parse_qsl(parsed.query, keep_blank_values=False):
            if key.lower() in UNWRAP_QUERY_KEYS:
                candidate = unquote(val).strip()
                if candidate.startswith("http://") or candidate.startswith("https://"):
                    found_nested = candidate
                    break
        if not found_nested or found_nested == current:
            break
        current = found_nested
    return current


def clean_product_url(url: str) -> str:
    """Remove parâmetros de afiliado/rastreamento e normaliza URLs de grandes lojas."""
    if not url or not url.startswith(("http://", "https://")):
        return url

    url = unwrap_affiliate_query(url.strip())
    parsed = urlparse(url)
    host = parsed.netloc.lower()

    # Amazon: encurta para o link canônico limpo /dp/ASIN
    if "amazon." in host:
        match = AMAZON_ASIN_RE.search(parsed.path)
        if match:
            asin = match.group(1).upper()
            clean_host = "www.amazon.com.br" if host.endswith(".com.br") else parsed.netloc
            return f"https://{clean_host}/dp/{asin}"

    # Filtra query params de rastreamento/afiliado
    kept_params: list[tuple[str, str]] = []
    for k, v in parse_qsl(parsed.query, keep_blank_values=False):
        kl = k.lower()
        if kl in TRACKING_EXACT_KEYS or any(kl.startswith(pref) for pref in TRACKING_PREFIXES):
            continue
        kept_params.append((k, v))

    # Mercado Livre: remove fragmentos gigantes de polycard/tracking
    fragment = "" if ("mercadolivre." in host or "mercadolibre." in host) else parsed.fragment

    # Amazon/outros: limpa sufixo /ref=... no path
    clean_path = re.sub(r"/ref=[^/?#]+", "", parsed.path)

    cleaned = urlunparse(
        (
            parsed.scheme,
            parsed.netloc,
            clean_path,
            "",
            urlencode(kept_params, doseq=True),
            fragment,
        )
    )
    return cleaned


def _extract_html_redirect(body: str, base_url: str) -> str | None:
    if not body:
        return None
    for regex in (PROMOBIT_CLICK_RE, META_REFRESH_RE, JS_LOCATION_RE):
        m = regex.search(body)
        if m:
            target = html.unescape(m.group(1)).strip()
            if target.startswith(("http://", "https://")):
                return target
            if target.startswith("/"):
                return urljoin(base_url, target)
    return None


async def resolve_direct_url(
    url: str,
    client: httpx.AsyncClient | None = None,
    max_hops: int = 6,
) -> str:
    """
    Resolve encurtadores, redirects do Promobit/Pelando e links de afiliados de grupos
    até o link direto e limpo do produto na loja.
    """
    if not url or not url.startswith(("http://", "https://")):
        return url

    cached = _URL_CACHE.get(url)
    if cached:
        return cached

    current = unwrap_affiliate_query(url.strip())
    if not is_redirector_url(current):
        cleaned = clean_product_url(current)
        _store_cache(url, cleaned)
        return cleaned

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "pt-BR,pt;q=0.9",
            },
            timeout=7.0,
            follow_redirects=False,
        )

    assert client is not None
    best_url = current
    try:
        for _ in range(max_hops):
            unwrapped = unwrap_affiliate_query(best_url)
            if unwrapped != best_url:
                best_url = unwrapped
                if not is_redirector_url(best_url):
                    break

            try:
                resp = await client.get(best_url, follow_redirects=False)
            except Exception as exc:
                logger.debug("Timeout/erro resolvendo %s: %s", best_url, exc)
                break

            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("location", "").strip()
                if not loc:
                    break
                next_url = urljoin(best_url, loc)
                if next_url == best_url:
                    break
                best_url = next_url
                continue

            if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", "").lower():
                next_from_html = _extract_html_redirect(resp.text[:15000], best_url)
                if next_from_html and next_from_html != best_url:
                    best_url = next_from_html
                    continue

            break
    finally:
        if owns_client:
            await client.aclose()

    final_url = clean_product_url(best_url)
    _store_cache(url, final_url)
    return final_url


def _store_cache(key: str, value: str) -> None:
    if len(_URL_CACHE) >= _CACHE_MAX:
        _URL_CACHE.clear()
    _URL_CACHE[key] = value
