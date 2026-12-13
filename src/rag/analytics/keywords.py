"""Extração de termos legíveis em português para nuvem de palavras (sem truncar radicais)."""

import re
import unicodedata

_TOKEN_RE = re.compile(r"[a-zA-ZÀ-ÿ0-9][a-zA-ZÀ-ÿ0-9_-]*")

ALLOWLIST_SHORT: frozenset[str] = frozenset(
    {"nf", "ip", "id", "bd", "db", "ui", "ux", "qa", "ti", "rh", "pj", "pf", "os"}
)

PT_CHAT_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "ao",
        "aos",
        "aquela",
        "aquelas",
        "aquele",
        "aqueles",
        "aquilo",
        "as",
        "ate",
        "até",
        "com",
        "como",
        "da",
        "das",
        "de",
        "dela",
        "delas",
        "dele",
        "deles",
        "depois",
        "do",
        "dos",
        "e",
        "ela",
        "elas",
        "ele",
        "eles",
        "em",
        "entre",
        "era",
        "essa",
        "essas",
        "esse",
        "esses",
        "esta",
        "está",
        "estao",
        "estão",
        "estas",
        "este",
        "estes",
        "eu",
        "faco",
        "faço",
        "fazer",
        "faz",
        "feito",
        "foi",
        "for",
        "funciona",
        "ha",
        "há",
        "isso",
        "isto",
        "ja",
        "já",
        "la",
        "lá",
        "lhe",
        "lhes",
        "mais",
        "mas",
        "me",
        "mesmo",
        "meu",
        "meus",
        "minha",
        "minhas",
        "muito",
        "na",
        "nao",
        "não",
        "nas",
        "nem",
        "no",
        "nos",
        "nós",
        "nossa",
        "nossas",
        "nosso",
        "nossos",
        "num",
        "numa",
        "o",
        "onde",
        "os",
        "ou",
        "para",
        "pela",
        "pelas",
        "pelo",
        "pelos",
        "pode",
        "podem",
        "poderia",
        "por",
        "porque",
        "porquê",
        "posso",
        "pra",
        "preciso",
        "pro",
        "quais",
        "qual",
        "quando",
        "quanto",
        "que",
        "quem",
        "quero",
        "sao",
        "são",
        "se",
        "sem",
        "ser",
        "sera",
        "será",
        "seu",
        "seus",
        "sistema",
        "so",
        "só",
        "sob",
        "sobre",
        "sua",
        "suas",
        "tambem",
        "também",
        "te",
        "tem",
        "têm",
        "ter",
        "teu",
        "ti",
        "toda",
        "todas",
        "todo",
        "todos",
        "tu",
        "tua",
        "tudo",
        "um",
        "uma",
        "umas",
        "uns",
        "ver",
        "voce",
        "você",
        "voces",
        "vocês",
    }
)


def _strip_accents(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def extract_keywords(question: str, *, max_terms: int = 20) -> list[str]:
    """Extrai termos únicos e legíveis da pergunta, removendo stopwords e ruído."""
    seen_folded: set[str] = set()
    keywords: list[str] = []

    for m in _TOKEN_RE.finditer(question.lower()):
        tok = m.group(0).strip("_-")
        if not tok or tok.isdigit():
            continue
        folded = _strip_accents(tok)
        if tok in PT_CHAT_STOPWORDS or folded in PT_CHAT_STOPWORDS:
            continue
        if len(folded) < 3 and folded not in ALLOWLIST_SHORT:
            continue
        if folded in seen_folded:
            continue
        seen_folded.add(folded)
        keywords.append(tok)
        if len(keywords) >= max_terms:
            break
    return keywords
