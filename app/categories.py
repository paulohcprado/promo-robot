from __future__ import annotations

from dataclasses import dataclass

from app.parser import normalize_text


@dataclass(frozen=True)
class CategoryDef:
    slug: str
    label: str
    emoji: str
    keywords: tuple[str, ...]
    source_hints: tuple[str, ...] = ()

    @property
    def display(self) -> str:
        return f"{self.emoji} {self.label}"


CATEGORIES: tuple[CategoryDef, ...] = (
    CategoryDef(
        slug="bebe",
        label="Bebês",
        emoji="🍼",
        keywords=(
            "fralda", "pampers", "huggies", "babysec", "mamypoko", "pom pom",
            "lenco umedecido", "lencos umedecidos", "toalha umedecida",
            "aptanutri", "aptamil", "nan comfor", "nan supreme", "nestogeno",
            "formula infantil", "leite infantil", "mamadeira", "chupeta",
            "bebe", "infantil", "maternidade", "carrinho de bebe", "berco",
            "cadeirinha", "bebe conforto", "pomada assadura", "bepantol baby",
            "hipoglos", "canguru", "babador", "enxoval", "extractor de leite",
            "bomba tira leite", "trocador", "banheira bebe",
        ),
        source_hints=("ofertasdospequenos", "babypromo"),
    ),
    CategoryDef(
        slug="pet",
        label="Pets",
        emoji="🐾",
        keywords=(
            "racao", "petisco", "tapete higienico", "areia higienica", "areia para gato",
            "arranhador", "coleira", "antipulgas", "nexgard", "bravecto", "simparic",
            "cachorro", "caes", "gatos", "felino", "canino", "cobasi", "petz", "petlove",
            "comedouro", "bebedouro pet", "caixa de transporte pet",
        ),
        source_hints=("petpromocoes",),
    ),
    CategoryDef(
        slug="games",
        label="Games",
        emoji="🎮",
        keywords=(
            "ps5", "ps4", "playstation", "xbox", "nintendo", "switch", "steam",
            "dualsense", "joycon", "gift card", "steelbook", "pokemon", "resident evil",
            "fifa", "fc 25", "fc 26", "zelda", "mario", "god of war", "elden ring",
            "cyberpunk", "back 4 blood", "f e a r", "controle sem fio", "jogo ",
            "nuuvem", "epic games", "game pass", "console ",
        ),
        source_hints=("ofertasadrenaline",),
    ),
    CategoryDef(
        slug="tecnologia",
        label="Tecnologia",
        emoji="💻",
        keywords=(
            "smartphone", "celular", "iphone", "galaxy", "motorola", "xiaomi", "redmi", "poco",
            "notebook", "laptop", "macbook", "tablet", "ipad", "kindle",
            "smart tv", "televisao", "qled", "oled", "monitor", "roku", "fire tv", "chromecast",
            "headset", "fone de ouvido", "earbuds", "airpods", "caixa de som", "jbl", "soundbar",
            "smartwatch", "relogio inteligente", "mi band",
            "ssd", "nvme", "hd externo", "pendrive", "cartao de memoria", "memoria ram", "ddr4", "ddr5",
            "placa de video", "rtx", "gtx", "radeon", "rx ", "processador", "ryzen", "intel core",
            "placa mae", "fonte 650", "fonte 750", "fonte 850", "gabinete", "water cooler", "air cooler",
            "teclado mecanico", "mouse gamer", "webcam", "microfone", "roteador", "wi fi", "mesh",
            "alexa", "echo dot", "echo pop", "power bank", "carregador", "cabo usb", "impressora",
            "camera", "gopro", "drone", "projetor", "nobreak",
        ),
        source_hints=("ofertasdecomputador", "guigapromos", "meupcnet"),
    ),
    CategoryDef(
        slug="casa",
        label="Casa",
        emoji="🏠",
        keywords=(
            "air fryer", "airfryer", "fritadeira", "aspirador", "robo aspirador", "mop",
            "cafeteira", "nespresso", "dolce gusto", "liquidificador", "batedeira", "mixer",
            "processador de alimentos", "panela", "frigideira", "tramontina", "pressao",
            "micro ondas", "microondas", "forno eletrico", "geladeira", "refrigerador",
            "maquina de lavar", "lava e seca", "lavadora", "lava loucas", "fogao", "cooktop",
            "depurador", "coifa", "ventilador", "circulador", "ar condicionado", "climatizador",
            "umidificador", "purificador", "bebedouro", "ferro de passar", "vaporizador",
            "sofa", "colchao", "cama ", "travesseiro", "jogo de lencol", "edredom", "toalha",
            "cadeira", "mesa ", "estante", "armario", "guarda roupa", "tapete", "cortina",
            "pote", "garrafa termica", "stanley", "copo termico", "talher", "faqueiro", "prato",
            "sanduicheira", "torradeira", "chaleira", "espremedor", "churrasqueira",
        ),
    ),
    CategoryDef(
        slug="mercado",
        label="Mercado",
        emoji="🛒",
        keywords=(
            "azeite", "cafe ", "capsula", "chocolate", "bombom", "biscoito", "bolacha",
            "cerveja", "heineken", "vinho", "espumante", "whisky", "gin ", "vodka", "energetico",
            "whey", "creatina", "suplemento", "vitamina", "colageno", "pre treino", "barra de proteina",
            "sabao em po", "sabao liquido", "omo ", "ariel", "amaciante", "downy", "detergente",
            "desinfetante", "agua sanitaria", "papel higienico", "papel toalha",
            "shampoo", "condicionador", "sabonete", "desodorante", "creme dental", "escova de dente",
            "protetor solar", "hidratante", "protetor diario", "absorvente", "barbeador", "gillette",
            "arroz", "feijao", "macarrao", "leite em po", "achocolatado", "nutella", "mel ",
        ),
    ),
    CategoryDef(
        slug="moda",
        label="Moda e Esporte",
        emoji="👟",
        keywords=(
            "tenis", "sapato", "sandalia", "chinelo", "havaianas", "bota ", "chuteira",
            "camisa", "camiseta", "polo ", "blusa", "jaqueta", "moletom", "casaco", "calca",
            "bermuda", "shorts", "vestido", "cueca", "meia ", "calcinha", "sutia",
            "mochila", "bolsa", "mala de viagem", "carteira", "cinto", "bone ", "oculos",
            "perfume", "eau de", "colonia", "maquiagem", "batom",
            "nike", "adidas", "puma", "olympikus", "asics", "fila", "mizuno", "new balance", "vans",
            "netshoes", "centauro", "bicicleta", "halter", "bola ", "minibola", "esteira",
        ),
    ),
    CategoryDef(
        slug="ferramentas",
        label="Ferramentas",
        emoji="🔧",
        keywords=(
            "furadeira", "parafusadeira", "alicate", "chave de fenda", "jogo de chaves",
            "chave catraca", "martelo", "serra ", "esmerilhadeira", "lixadeira", "trena",
            "bosch", "makita", "dewalt", "wap", "karcher", "lavadora de alta pressao",
            "compressor", "pneu", "oleo de motor", "bateria automotiva", "lampada led",
            "extensao eletrica", "escada", "caixa de ferramentas", "multimetro", "solda",
        ),
    ),
)

CATEGORY_BY_SLUG: dict[str, CategoryDef] = {c.slug: c for c in CATEGORIES}
OTHER_CATEGORY = CategoryDef(slug="outros", label="Outros", emoji="📦", keywords=())


def get_category_meta(slug: str | None) -> CategoryDef:
    if not slug:
        return OTHER_CATEGORY
    return CATEGORY_BY_SLUG.get(slug.lower(), OTHER_CATEGORY)


def list_selectable_categories() -> list[dict[str, str]]:
    return [
        {"slug": c.slug, "label": c.label, "emoji": c.emoji, "display": c.display}
        for c in CATEGORIES
    ]


def classify_offer(
    title: str,
    store: str = "",
    source_name: str = "",
    raw_text: str = "",
) -> str:
    """Classifica automaticamente uma oferta em uma categoria principal."""
    norm_title = f" {normalize_text(title)} "
    norm_extra = f" {normalize_text(f'{store} {raw_text[:250]}')} "
    norm_source = normalize_text(source_name).replace(" ", "")

    # 1) Pontuação baseada em título (peso 3) + contexto/loja (peso 1)
    scores: dict[str, int] = {}
    for cat in CATEGORIES:
        score = 0
        for kw in cat.keywords:
            if kw in norm_title:
                score += 3
            elif kw in norm_extra:
                score += 1
        if cat.source_hints and any(hint in norm_source for hint in cat.source_hints):
            score += 2
        if score > 0:
            scores[cat.slug] = score

    if not scores:
        return "outros"

    # Desempate respeitando a ordem de especificidade definida em CATEGORIES
    best_slug = max(
        scores.keys(),
        key=lambda slug: (scores[slug], -next(i for i, c in enumerate(CATEGORIES) if c.slug == slug)),
    )
    return best_slug
