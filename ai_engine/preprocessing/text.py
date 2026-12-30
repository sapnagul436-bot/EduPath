"""Text normalisation, alias handling and tokenisation."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any, Dict, List, Optional

PHRASE_ALIASES: Dict[str, str] = {
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "dl": "deep learning",
    "nlp": "natural language processing",
    "js": "javascript",
    "ds": "data science",
    "cs": "computer science",
    "dsa": "data structures and algorithms",
    "oop": "object oriented programming",
    "iot": "internet of things",
    "db": "database",
    "dbms": "database",
    "nodejs": "node js",
    "reactjs": "react",
    "react js": "react",
    "vuejs": "vue",
    "powerbi": "power bi",
    "ms excel": "excel",
    "microsoft excel": "excel",
    "cyber security": "cybersecurity",
    "web dev": "web development",
    "k8s": "kubernetes",
    "postgres": "postgresql",
}
TOKEN_ALIASES: Dict[str, str] = {k: v for k, v in PHRASE_ALIASES.items() if " " not in k}

STOPWORDS = frozenset(
    """a an the and or of in on at to for from with by as is are was were be been this that these those it its
    your you our we their they his her he she will can may must should would could than then so such not no
    into over under about via per up out off all any each more most other some new""".split()
)
# Extra words that carry no field-of-study information.
ACADEMIC_STOPWORDS = frozenset(
    "department faculty school college institute studies programme program degree bs bsc ba ms msc bachelor bachelors master masters of".split()
)

_PUNCT = re.compile(r"[\-_/\\|,;:!?()\[\]{}\"\u201c\u201d*=<>~^@$%]+")
_TOKEN = re.compile(r"[^\W_][^\W_]*[+#]*")


def normalize_text(value: Any) -> str:
    """Lower-case, strip punctuation noise and collapse whitespace."""
    if value is None:
        return ""
    s = unicodedata.normalize("NFKC", str(value)).lower()
    s = s.replace("&", " and ").replace("'", "").replace("\u2019", "")
    s = re.sub(r"\.(?=\s|$)", " ", s)
    s = re.sub(r"(?<=\w)\.(?=\w)", "", s)
    s = _PUNCT.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip(" .")


def normalize_term(value: Any) -> str:
    """Normalise a skill/interest style term and resolve whole-phrase aliases."""
    s = normalize_text(value)
    return PHRASE_ALIASES.get(s, s)


def stem(token: str) -> str:
    """Very light plural stemmer (applied symmetrically to both sides)."""
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def match_tokens(text: Any) -> List[str]:
    """Tokens used for matching: alias-expanded and lightly stemmed."""
    return list(_match_tokens_cached(str(text)) if text is not None else ())


@lru_cache(maxsize=65536)
def _match_tokens_cached(text: str) -> tuple:
    norm = normalize_text(text)
    if not norm:
        return ()
    out: List[str] = []
    expanded = False
    for tok in _TOKEN.findall(norm):
        alias = TOKEN_ALIASES.get(tok)
        if alias:
            expanded = True
            out.extend(stem(t) for t in alias.split())
        else:
            out.append(stem(tok))
    if expanded:
        out = _dedupe_adjacent(out)
    return tuple(out)


def _dedupe_adjacent(tokens: List[str]) -> List[str]:
    """Collapse immediately repeated n-grams ('artificial intelligence artificial intelligence')."""
    changed = True
    while changed:
        changed = False
        for n in (4, 3, 2, 1):
            i = 0
            while i + 2 * n <= len(tokens):
                if tokens[i : i + n] == tokens[i + n : i + 2 * n]:
                    del tokens[i + n : i + 2 * n]
                    changed = True
                else:
                    i += 1
    return tokens


def is_content(token: str) -> bool:
    return len(token) >= 2 and token not in STOPWORDS and not token.isdigit()


def content_tokens(text: Any, extra_stop: frozenset = frozenset()) -> List[str]:
    return [t for t in match_tokens(text) if is_content(t) and t not in extra_stop]


def normalize_list(values: Any) -> List[str]:
    """Normalise a list of terms; drop empties and duplicates, keep order."""
    out: List[str] = []
    seen = set()
    for v in values or []:
        t = normalize_term(v)
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def normalize_slug(value: Any) -> Optional[str]:
    s = normalize_text(value).replace(" ", "-")
    return s or None


def normalize_id(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip().lower()
    return s or None
