from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass
class OfferInput:
    title: str
    price: float | None
    store: str
    url: str
    source_type: str  # "web" | "telegram" | "rss"
    source_name: str
    raw_text: str = ""
    image_url: str = ""
    fingerprint: str = ""

    def __post_init__(self) -> None:
        self.title = clean_title(self.title)
        if not self.store:
            self.store = detect_store(self.url, f"{self.title} {self.raw_text}")
        if not self.fingerprint:
            self.fingerprint = make_fingerprint(self.title, self.price, self.url, self.store)


URL_REGEX = re.compile(r"https?://[^\s<>()\[\]\"']+", re.IGNORECASE)

# Padrões de preço em BRL
EXPLICIT_PROMO_PRICE_RE = re.compile(
    r"(?:por(?:\s+apenas)?|apenas|sai(?:\s+por)?|baixou\s+para|pre[çc]o|valor|pix|vista)\s*:?\s*R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{1,2})?|[0-9]+(?:,[0-9]{1,2})?)",
    re.IGNORECASE,
)
GENERAL_BRL_RE = re.compile(
    r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{1,2})?|[0-9]+(?:,[0-9]{1,2})?)",
    re.IGNORECASE,
)
INSTALLMENT_LINE_RE = re.compile(r"\b\d{1,2}\s*x\s*(?:de)?\s*R\$", re.IGNORECASE)
OLD_PRICE_RE = re.compile(
    r"(?:^|\s)de\s*:?\s*R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{1,2})?|[0-9]+(?:,[0-9]{1,2})?)",
    re.IGNORECASE,
)

STORE_DOMAINS: list[tuple[str, str]] = [
    ("amazon.", "Amazon"),
    ("amzn.to", "Amazon"),
    ("mercadolivre.", "Mercado Livre"),
    ("mercadolibre.", "Mercado Livre"),
    ("meli.la", "Mercado Livre"),
    ("shopee.", "Shopee"),
    ("shope.ee", "Shopee"),
    ("magazineluiza.", "Magalu"),
    ("magalu.", "Magalu"),
    ("kabum.", "KaBuM!"),
    ("casasbahia.", "Casas Bahia"),
    ("extra.com.br", "Extra"),
    ("pontofrio.", "Ponto"),
    ("ponto.com.br", "Ponto"),
    ("aliexpress.", "AliExpress"),
    ("s.click.aliexpress.", "AliExpress"),
    ("terabyteshop.", "Terabyte"),
    ("pichau.", "Pichau"),
    ("carrefour.", "Carrefour"),
    ("americanas.", "Americanas"),
    ("submarino.", "Submarino"),
    ("netshoes.", "Netshoes"),
    ("centauro.", "Centauro"),
    ("nike.com", "Nike"),
    ("adidas.com", "Adidas"),
    ("samsung.com", "Samsung"),
    ("dell.com", "Dell"),
    ("fastshop.", "Fast Shop"),
    ("drogasil.", "Drogasil"),
    ("drogaraia.", "Droga Raia"),
    ("paguemenos.", "Pague Menos"),
    ("cobasi.", "Cobasi"),
    ("petz.", "Petz"),
    ("petlove.", "Petlove"),
    ("shein.", "Shein"),
    ("madeiramadeira.", "MadeiraMadeira"),
    ("leroymerlin.", "Leroy Merlin"),
    ("girafa.", "Girafa"),
    ("steampowered.", "Steam"),
    ("nuuvem.", "Nuuvem"),
    ("epicgames.", "Epic Games"),
    ("playstation.", "PlayStation"),
    ("xbox.", "Xbox"),
    ("nintendo.", "Nintendo"),
    ("eletroclub.", "Eletroclub"),
]

STORE_TEXT_PATTERNS: list[tuple[str, str]] = [
    ("mercado livre", "Mercado Livre"),
    ("mercadolivre", "Mercado Livre"),
    ("amazon", "Amazon"),
    ("shopee", "Shopee"),
    ("magalu", "Magalu"),
    ("magazine luiza", "Magalu"),
    ("kabum", "KaBuM!"),
    ("casas bahia", "Casas Bahia"),
    ("aliexpress", "AliExpress"),
    ("terabyte", "Terabyte"),
    ("pichau", "Pichau"),
    ("carrefour", "Carrefour"),
    ("americanas", "Americanas"),
    ("submarino", "Submarino"),
    ("netshoes", "Netshoes"),
    ("centauro", "Centauro"),
    ("fast shop", "Fast Shop"),
    ("drogasil", "Drogasil"),
    ("droga raia", "Droga Raia"),
    ("cobasi", "Cobasi"),
    ("petlove", "Petlove"),
]


def normalize_text(text: str) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-zA-Z0-9\s\-]", " ", ascii_text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def clean_title(text: str) -> str:
    if not text:
        return ""
    text = URL_REGEX.sub("", text)
    # Remove menções de canal (@canal) e hashtags soltas no início
    text = re.sub(r"(?:^|\s)[@#][\w_]+", " ", text)
    # Remove emojis/setas/símbolos decorativos no início e fim
    text = re.sub(r"^[\s\-|•·►▶➡➡️👉👇🔥🚨⚡💥🛒✅✔☑️🔹🔸▪️⭐🌟🏷️📦🛍️🎉⚠️📍✨💎🎁]+", "", text)
    text = re.sub(r"[\s\-|•·🔥🚨⚡💥🛒👇👉✨]+$", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 180:
        text = text[:177].rstrip() + "..."
    return text


def format_brl(value: float | None) -> str:
    if value is None:
        return "Preço não informado"
    formatted = f"{value:,.2f}"
    return "R$ " + formatted.replace(",", "X").replace(".", ",").replace("X", ".")


def parse_brl_price(raw: str | float | int | None) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return round(val, 2) if val > 0 else None

    s = str(raw).strip()
    if not s:
        return None
    s = re.sub(r"R\$|\s", "", s, flags=re.IGNORECASE)
    if not s:
        return None

    # Caso brasileiro com vírgula decimal: 1.299,90 ou 55,71
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        # Se tiver ponto com exatamente 3 dígitos após ele (ex: 1.299), é separador de milhar
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
            s = s.replace(".", "")

    try:
        val = float(s)
        return round(val, 2) if val > 0 else None
    except ValueError:
        return None


def extract_best_price(text: str) -> float | None:
    if not text:
        return None

    # Remove trechos de parcelamento (ex: "em até 10x de R$ 29,90")
    sanitized_lines: list[str] = []
    for line in text.splitlines():
        cleaned_line = re.sub(
            r"(?:em\s+at[eé]\s+)?\d{1,2}\s*x\s*(?:de\s*)?R\$\s*[0-9.,]+(?:\s*sem\s*juros)?",
            " ",
            line,
            flags=re.IGNORECASE,
        )
        # Remove preços unitários por tira/unidade/kg/ml (ex: "(R$1,19 / Tira)", "R$ 0,89 por unidade")
        cleaned_line = re.sub(
            r"\(?\s*R\$\s*[0-9.,]+\s*(?:/|por\s+cada|por)\s*(?:tira|tiras|un|unid|unidade|unidades|fralda|fraldas|lenco|lencos|kg|g|l|ml|litro|capsula|capsulas|dose|sache|rolo|par)\b[^)\n]*\)?",
            " ",
            cleaned_line,
            flags=re.IGNORECASE,
        )
        # Remove menções de frete/desconto de cupom pequeno ("frete R$ 15", "cupom de R$ 20")
        cleaned_line = re.sub(
            r"(?:frete|entrega|economize|desconto(?:\s+de)?|off\s+de|cupom(?:\s+de)?)\s*:?\s*R\$\s*[0-9.,]+",
            " ",
            cleaned_line,
            flags=re.IGNORECASE,
        )
        sanitized_lines.append(cleaned_line)
    sanitized = "\n".join(sanitized_lines)

    # 1) Prioriza preço explicitamente promocional ("por R$ 55,71", "no pix R$ 1.200")
    explicit_matches = [parse_brl_price(m.group(1)) for m in EXPLICIT_PROMO_PRICE_RE.finditer(sanitized)]
    explicit_prices = [p for p in explicit_matches if p is not None and p >= 1.0]
    if explicit_prices:
        return min(explicit_prices)

    # 2) Extrai todos os R$ restantes, removendo explicitamente os marcados como "De R$ ..."
    old_prices = {
        parse_brl_price(m.group(1))
        for m in OLD_PRICE_RE.finditer(sanitized)
    }
    all_prices = [parse_brl_price(m.group(1)) for m in GENERAL_BRL_RE.finditer(sanitized)]
    valid_prices = [p for p in all_prices if p is not None and p >= 1.0]
    if not valid_prices:
        return None

    non_old = [p for p in valid_prices if p not in old_prices]
    if non_old:
        return min(non_old)
    return min(valid_prices)


def extract_urls(text: str) -> list[str]:
    if not text:
        return []
    urls = []
    for match in URL_REGEX.findall(text):
        cleaned = match.rstrip(".,;:!?)")
        if cleaned not in urls:
            urls.append(cleaned)
    return urls


def detect_store(url: str = "", text: str = "") -> str:
    lower_url = (url or "").lower()
    for domain, store_name in STORE_DOMAINS:
        if domain in lower_url:
            return store_name

    lower_text = normalize_text(text)
    for pattern, store_name in STORE_TEXT_PATTERNS:
        if pattern in lower_text:
            return store_name

    if url:
        host = urlparse(url).netloc.lower().replace("www.", "")
        if host:
            part = host.split(".")[0]
            if part and part not in {"t", "bit", "tinyurl", "linktr", "gatry", "pelando", "promobit"}:
                return part.capitalize()

    return "Loja Online"


def make_fingerprint(title: str, price: float | None, url: str, store: str) -> str:
    norm_title = normalize_text(title)[:80]
    norm_store = normalize_text(store)
    price_bucket = f"{price:.2f}" if price is not None else "none"

    url_key = ""
    if url:
        parsed = urlparse(url)
        url_key = f"{parsed.netloc.lower()}{parsed.path.rstrip('/')}"

    payload = f"{norm_title}|{price_bucket}|{norm_store}|{url_key}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def extract_title_from_telegram_text(text: str) -> str:
    """Escolhe a linha que realmente descreve o produto, pulando hashtags, @canais, preços e avisos."""
    title_candidates: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        # Pula linhas que são basicamente #hashtags e/ou @canal (ex: "#Fraldas@OfertasDosPequenos")
        without_tags = re.sub(r"[#@][\w_]+", "", stripped)
        without_tags = re.sub(r"[\s\-|•·/]+", "", without_tags)
        if len(without_tags) < 4:
            continue

        line = clean_title(stripped)
        if not line or len(line) < 5:
            continue
        low = normalize_text(line)
        # Pula linhas que são só preço, cupom ou instruções genéricas
        if re.fullmatch(r"(?:de\s+|por\s+|preco\s+|valor\s+)?r\s*\d+.*", low):
            continue
        if any(
            low.startswith(prefix)
            for prefix in (
                "preco",
                "por r",
                "de r",
                "cupom",
                "use o cupom",
                "aplique o cupom",
                "compre aqui",
                "link",
                "acesse",
                "pegue aqui",
                "resgate",
                "frete gratis",
                "vendido e entregue",
                "menor preco",
                "oferta",
                "marque recorrencia",
                "mais grupos",
                "siga nosso",
                "entre no grupo",
                "atencao",
            )
        ) and len(low) < 55:
            continue
        title_candidates.append(line)

    if title_candidates:
        return title_candidates[0]
    for raw_line in text.splitlines():
        cleaned = clean_title(raw_line)
        if len(cleaned) >= 4:
            return cleaned
    return ""


def parse_telegram_message(
    text: str,
    source_name: str,
    fallback_url: str = "",
    urls_from_entities: list[str] | None = None,
) -> OfferInput | None:
    if not text or len(text.strip()) < 8:
        return None

    price = extract_best_price(text)
    urls = list(urls_from_entities or [])
    for found_url in extract_urls(text):
        if found_url not in urls:
            urls.append(found_url)

    # Ignora links internos de convite do próprio Telegram se houver um link de loja
    shop_urls = [u for u in urls if "t.me/" not in u.lower()]
    target_url = shop_urls[0] if shop_urls else (urls[0] if urls else fallback_url)

    # Precisa ter pelo menos preço OU link de loja para parecer uma oferta real
    if price is None and not shop_urls:
        return None

    title = extract_title_from_telegram_text(text)
    if not title or len(title) < 4:
        return None

    store = detect_store(target_url, text)
    return OfferInput(
        title=title,
        price=price,
        store=store,
        url=target_url,
        source_type="telegram",
        source_name=source_name,
        raw_text=text[:1500],
    )
