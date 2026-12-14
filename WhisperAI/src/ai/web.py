"""Short-lived, cookie-free public search and text extraction."""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlsplit, urlunsplit

import aiohttp
from bs4 import BeautifulSoup
from defusedxml import ElementTree

from .research import Source, safe_url


def public_ip(value):
    ip = ipaddress.ip_address(value)
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not ip.is_loopback and not ip.is_link_local and not ip.is_unspecified)


class PublicResolver(aiohttp.resolver.ThreadedResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        # Filter the addresses used by the actual connection, not an earlier
        # DNS lookup. No requests to the LAN, loopback or metadata endpoints.
        records = await super().resolve(host, port, family)
        if not records or not all(public_ip(r["host"]) for r in records):
            raise OSError("Nonpublic destination")
        return records


async def fetch(client, url, *, params=None, article=False):
    if not safe_url(url):
        return b""
    async with client.get(url, params=params, allow_redirects=False) as response:
        if response.status != 200:
            return b""
        if article and response.content_type not in ("text/html", "application/xhtml+xml"):
            return b""
        limit = 850_000 if article else 550_000
        data = bytearray()
        async for block in response.content.iter_chunked(16384):
            if len(data) + len(block) > limit:
                if article:
                    break
                return b""
            data.extend(block)
        return bytes(data)


def clean(s):
    return " ".join(s.split())


def result(title, url, excerpt, date=""):
    if url.startswith("//"):
        url = "https:" + url
    if not safe_url(url):
        return None
    p = urlsplit(url)
    if p.hostname in ("duckduckgo.com", "www.duckduckgo.com"):
        url = parse_qs(p.query).get("uddg", [""])[0]
        if not safe_url(url):
            return None
        p = urlsplit(url)
    if not title or p.hostname in ("www.bing.com", "bing.com", "duckduckgo.com"):
        return None
    url = urlunsplit(p._replace(fragment=""))
    return Source(clean(title)[:165], url, clean(excerpt)[:580], date)


def duck_results(data):
    doc = BeautifulSoup(data, "html.parser")
    hits = []
    for row in doc.select(".result")[:14]:
        link, snippet = row.select_one(".result__a"), row.select_one(".result__snippet")
        if link and snippet and "result--ad" not in row.get("class", []):
            hit = result(link.get_text(" ", strip=True), link.get("href", ""),
                         snippet.get_text(" ", strip=True))
            if hit:
                hits.append(hit)
    return hits


def rss_results(data, news=False):
    hits = []
    for item in ElementTree.fromstring(data).findall("./channel/item")[:16]:
        title, url = item.findtext("title", ""), item.findtext("link", "")
        date = ""
        if news and item.findtext("pubDate"):
            stamp = parsedate_to_datetime(item.findtext("pubDate"))
            if (datetime.now(timezone.utc) - stamp).days > 14:
                continue
            date = stamp.date().isoformat()
        snippet = "News headline only." if news else item.findtext("description", "")
        hit = result(title, url, snippet, date)
        if hit:
            hits.append(hit)
    return hits


async def engine(client, plan, name):
    try:
        if name == "duck":
            data = await fetch(client, "https://html.duckduckgo.com/html/", params={"q": plan.query})
            return duck_results(data) if data else []
        if name == "news":
            data = await fetch(client, "https://news.google.com/rss/search",
                               params={"q": plan.query + " when:7d"})
        else:
            data = await fetch(client, "https://www.bing.com/search",
                               params={"q": plan.query, "format": "rss"})
        return rss_results(data, name == "news") if data else []
    except Exception:
        # An unavailable or malformed feed must not suppress the other results.
        return []


STOP = set("the what this that with who why where when how which from have were are for and was "
           "today now current latest news about can you does did has get que des les dans sur est "
           "cual como los las una del die der das und".split())


def terms(text):
    return {w for w in re.findall(r"\w+", text.casefold()) if w not in STOP and len(w) >= 2}


def overlap(keys, text):
    haystack = text.casefold()
    return sum(k in haystack for k in keys) / max(1, len(keys))


def rank(plan, lists):
    keys = terms(plan.query) or {plan.query.casefold()}
    candidates = []
    for hits in lists:
        for idx, item in enumerate(hits):
            match = overlap(keys, item.title + " " + item.excerpt)
            if match < .32:
                continue
            score = match * 5 + overlap(keys, item.title) * 2 + 1 / (idx + 1)
            if item.host.endswith((".gov", ".edu", ".int", ".ac.uk", ".gc.ca", ".gov.uk")):
                score += 1
            if item.published and plan.fresh:
                score += .9
            candidates.append((score, item))
    selected, domains, titles = [], set(), set()
    for _, item in sorted(candidates, key=lambda pair: -pair[0]):
        title = clean(item.title.casefold())
        if item.host in domains or title in titles:
            continue
        selected.append(item)
        domains.add(item.host)
        titles.add(title)
        if len(selected) >= 4:
            break
    return selected


def passages(data, query):
    doc = BeautifulSoup(data, "html.parser", from_encoding="utf-8")
    for tag in doc.select("script,style,form,nav,aside,footer,header,iframe,noscript,template,[hidden]"):
        tag.decompose()
    main = doc.select_one("article,main") or doc
    keys = terms(query)
    candidates = []
    for i, p in enumerate(main.select("p,li")[:250]):
        text = clean(p.get_text(" ", strip=True))
        if len(text) < 55 or len(text) > 1600 or re.search("cookies|subscribe|sign in", text, re.I):
            continue
        match = overlap(keys, text)
        if match:
            candidates.append((match + 0.1 / (1 + i), text))
    return " ".join(t for _, t in sorted(candidates, reverse=True)[:2])[:900]


async def enrich(client, item, query):
    if item.published or item.url.lower().endswith(".pdf"):
        return item
    try:
        async with asyncio.timeout(3.5):
            data = await fetch(client, item.url, article=True)
            if data:
                passage = await asyncio.to_thread(passages, data, query)
                if passage and passage not in item.excerpt:
                    return replace(item, excerpt=(item.excerpt + " " + passage)[:1200])
    except Exception:
        pass
    return item


async def collect(client, plan, feeds, quick):
    """Keep useful replies even if a different search provider stalls."""
    pending = {asyncio.create_task(engine(client, plan, name)) for name in feeds}
    clock = asyncio.get_running_loop().time
    stop = clock() + ((2.9 if plan.fresh else 1.75) if quick else 4.5)
    results = []
    try:
        while pending:
            done, pending = await asyncio.wait(pending, timeout=max(0, stop - clock()),
                                               return_when=asyncio.FIRST_COMPLETED)
            if not done:
                break
            results.extend(task.result() for task in done)
            hits = rank(plan, results)
            if len(hits) >= 2 and any(len(s.excerpt) >= 65 for s in hits):
                grace = (.25 if plan.fresh else .09) if quick else .55
                stop = min(stop, clock() + grace)
        return rank(plan, results)
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


async def search(plan, progress, *, quick=False):
    progress("Searching the web…")
    timeout = aiohttp.ClientTimeout(total=5, connect=2.8)
    connector = aiohttp.TCPConnector(resolver=PublicResolver(), limit=6)
    async with aiohttp.ClientSession(
            connector=connector, timeout=timeout, trust_env=False, cookie_jar=aiohttp.DummyCookieJar(),
            headers={"User-Agent": "WhisperAI/1.0 (Windows desktop question assistant)"}) as client:
        feeds = ["duck", "bing"] + (["news"] if plan.fresh else [])
        selected = await collect(client, plan, feeds, quick)
        if not selected:
            return []
        if quick:
            # Use ranked snippets directly. Skip a second round of page fetches.
            return [replace(item, excerpt=item.excerpt[:360]) for item in selected[:3]]
        progress("Reading sources…")
        return list(await asyncio.gather(*(enrich(client, item, plan.query) for item in selected)))
