"""Decide locally whether a short, public search is appropriate."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

# Exclusion is intentionally conservative. These heuristics are not a guarantee
# that a fragment is public. Web search can also be disabled entirely.
PRIVATE = re.compile(
    r"[@\\{}<>|\x00-\x08]|://|www\.|[a-zA-Z0-9_-]{28,}|\d(?:[ .()-]*\d){6,}|"
    r"\b(?:password|passcode|secret|token|credentials?|confidential|private|internal|"
    r"account|address|patient|diagnosis|invoice|passport|ssn|sin|phone|email|"
    r"my|mine|we|our|me|i|mon|ma|mes|mi|mis|mein|mijn|minha|meu)\b|"
    r"\b(?:api|access|private)[ _-]?key|(?:sk|pk)-[a-z0-9]|"
    r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b|(?:我的|我家|私の|내가|我的密码)",
    re.I,
)
LOCAL_TASK = re.compile(
    r"\b(?:translate|rewrite|rephrase|proofread|grammar|spellcheck|summari[sz]e|"
    r"compose|write|brainstorm|draft|poem|story|riddle|debug|refactor|"
    r"solve|simplify|factorize|evaluate|multiply|calculate|integrate|derivative|"
    r"plus|minus|multiplied|divided|equation|traduire|traducir|réécris)\b|"
    r"\d\s*(?:[+×*/^=÷]|-(?=\s))\s*\d|^(\s*[-+×*/^=÷\d ,.()%−π]+\s*)$|"
    r"\b(?:word problem|logic puzzle)\b|"
    r"(^|\s)(?:def |import |function |class |SELECT |const |var )|[;\x60]|(?:翻译|翻譯|改写|計算)",
    re.I,
)
QUESTION = re.compile(
    r"[?？]|^(?:what|when|why|who|where|how|which|explain|define|compare|list|"
    r"tell|find|search|look up|is|are|do|does|did|can|was|has|have|give|"
    r"qui|quel\w*|où|quand|comment|pourquoi|combien|qué|cuándo|quién|cómo|"
    r"wer|wie|wann|warum|was|wo|welche\w*|o que|quem|qual|cosa|chi|quando)\b|"
    r"(?:什么|为什么|哪里|是谁|哪年|なぜ|いつ|어디|когда|что|كيف|متى|ما هو)", re.I,
)
FRESH = re.compile(
    r"\b(?:latest|news|current(?:ly)?|today|tonight|now|recent\w*|yesterday|"
    r"this (?:week|month|year)|breaking|live|updates?|score|price|weather|forecast|"
    r"aujourd.hui|actualités?|maintenant|hoy|últim\w*|aktuell\w*|heute)\b|"
    r"(?:今天|最新|現在|今の|오늘|сегодня|الآن)", re.I,
)
PREAMBLE = re.compile(
    r"^(?:(?:please |can you |could you |tell me |look up |search (?:for )?|find )+)?"
    r"(?:(?:who|when|where|what|which|why|how) (?:is|are|was|were|do|does|did|has|have) )?"
    r"(?:(?:the|a|an) )?", re.I,
)
OPTIONS = re.compile(r"(?:^|\s+)(?:\(?[a-dA-D][.)]|[1-4][)])\s+")
HOST = re.compile(r"(?=.{3,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def safe_url(url):
    if not isinstance(url, str) or len(url) > 2048 or re.search(r"[\x00-\x20\\\x7f]", url):
        return False
    try:
        p = urlsplit(url)
        host = p.hostname or ""
        return bool(p.scheme == "https" and not p.username and not p.password
                    and p.netloc.lower() == host and HOST.fullmatch(host)
                    and not host.endswith((".local", ".localhost", ".internal", ".home", ".arpa")))
    except ValueError:
        return False


@dataclass(frozen=True)
class Source:
    title: str
    url: str
    excerpt: str = ""
    published: str = ""

    @property
    def host(self):
        return (urlsplit(self.url).hostname or "").removeprefix("www.")


@dataclass(frozen=True)
class Plan:
    query: str
    fresh: bool


def plan_search(config, text):
    if config.web_search == "Off" or config.mode in ("Grammar", "Translate"):
        return None
    text = re.sub(r"^(?:could you |can you |please )?(?:tell|show) me ", "", text.strip(), flags=re.I)
    if len(text) > 1200 or PRIVATE.search(text) or LOCAL_TASK.search(text):
        return None
    if re.search(r"\d.*\d", text) and re.search(
            r"\b(?:if|each|twice|total|times|per cent|ratio|more than|less than)\b", text, re.I):
        return None
    # For multiple-choice questions, search the stem, never the answer list.
    first = OPTIONS.split(text.strip(), maxsplit=1)[0].strip()
    if len(first) > 280 or "\n" in first:
        return None
    fresh = bool(FRESH.search(first))
    if config.web_search == "Auto" and not (fresh or QUESTION.search(first)):
        return None
    query = PREAMBLE.sub("", first).strip(" ?¿？！.!")
    query = " ".join(query.split())
    if len(query) > 200 or len(query) < 3 or not any(c.isalpha() for c in query):
        return None
    return Plan(query, fresh)
