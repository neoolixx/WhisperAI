"""Route a question once, then stream the provider's answer and verified links."""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

from src.core.config import Problem
from .calculator import calculate
from .provider import generate
from .research import Source, plan_search


@dataclass(frozen=True)
class Answer:
    text: str
    sources: tuple[Source, ...] = ()
    label: str = ""

    def copy_text(self):
        if not self.sources:
            return self.text
        links = "\n".join(f"[{i}] {ref.url}" for i, ref in enumerate(self.sources, 1))
        return self.text + "\n\n" + links


HARD = re.compile(
    r"(?:\b(?:prove|reason|logic|infer|deduce|puzzle|probability|ratio|percent|"
    r"compare|solve|derive|calculate|algebra|equation|simplify|differentiate|"
    r"integrate|debug|optimize|complexity|algorithm|steps?|except|false|"
    r"incorrect|correct answer|which of|how many|how much|explain why)\b|"
    r"\d.*\d|\b[Aa][.)] .*\b[Bb][.)] |[=∑√∫])", re.I | re.S,
)


async def answer(config, key, text, emit, progress):
    if not text.strip():
        raise Problem("Select some text or enter a question first.")
    if config.mode in ("Quick Answer", "Full Answer"):
        result = calculate(text)
        if result is not None:
            return Answer(result, label="Calculator")
    if not config.model:
        raise Problem("Choose a model in Settings first.")
    if config.provider != "Ollama" and not key:
        raise Problem(f"Add your {config.provider} API key in Settings.")

    plan = plan_search(config, text)
    sources = ()
    label = ""
    if plan:
        try:
            from .web import search
            quick = config.mode == "Quick Answer"
            async with asyncio.timeout(4 if quick else 9):
                sources = tuple(await search(plan, progress, quick=quick))
        except (ImportError, OSError, TimeoutError):
            pass
        if not sources and plan.fresh:
            raise Problem("No current sources were available. Try again or rephrase the question.")
        if not sources:
            label = "No web results"

    reason = (config.mode in ("Explain", "Full Answer") and (
        (not sources and (bool(HARD.search(text)) or len(text) > 350))
        or bool(re.search(r"\b(?:except|least likely|reasoning|disprove|deduce|incorrect|not true)\b", text, re.I))
    ))
    progress("Comparing sources…" if sources else "Working it out…" if reason else "Thinking…")
    content = await generate(config, key, text, emit, sources=sources,
                             reasoning=reason, searched=bool(plan))
    # Keep only publisher numbers that actually exist. URLs come from
    # search metadata, never from model-generated markup.
    if sources:
        content = re.sub(r"\[(\d{1,4})\]", lambda m: m[0] if 1 <= int(m[1]) <= len(sources) else "", content)
    return Answer(content, sources, label)
