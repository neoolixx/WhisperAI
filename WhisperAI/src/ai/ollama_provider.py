from ollama import AsyncClient

from src.core.config import Problem


def local(name):
    return not name.lower().endswith((":cloud", "-cloud", "@cloud"))


async def reject_remote(response):
    # ShowResponse can discard unknown JSON fields. Inspect the metadata
    # before sending any user text to /api/chat.
    if response.request.url.path == "/api/show" and response.is_success:
        await response.aread()
        metadata = response.json()
        if metadata.get("remote_model") or metadata.get("remote_host"):
            raise Problem("Choose a downloaded local Ollama model.")


class Ollama:
    def __init__(self, reasoning=False, grounded=False):
        self.reasoning = reasoning
        self.grounded = grounded

    def client(self):
        return AsyncClient(host="http://127.0.0.1:11434", timeout=120,
                           follow_redirects=False, trust_env=False,
                           event_hooks={"response": [reject_remote]})

    async def models(self):
        async with self.client() as client:
            items = (await client.list()).models
            return [m.model for m in sorted(items, key=lambda item: item.size or float("inf"))
                    if m.model and local(m.model)]

    async def warm(self, model):
        if not model or not local(model):
            return
        async with self.client() as client:
            info = await client.show(model)
            options = {"num_ctx": 8192} if "thinking" in (info.capabilities or []) else None
            await client.chat(model=model, messages=[], keep_alive="20m", options=options)

    async def stream(self, model, instructions, text):
        async with self.client() as client:
            if not local(model):
                raise Problem("Choose a downloaded local Ollama model.")
            info = await client.show(model)
            capabilities = info.capabilities or []
            think = self.reasoning if "thinking" in capabilities else None
            options = {}
            if self.grounded or think is not None:
                options["num_ctx"] = 8192 if len(text) <= 10000 else (16384 if len(text) <= 22000 else 32768)
            if self.grounded:
                options["temperature"] = .25
            messages = [{"role": "system", "content": instructions}, {"role": "user", "content": text}]
            chunks = await client.chat(model=model, messages=messages, stream=True,
                                       think=think, options=options or None, keep_alive="20m")
            done = False
            async for part in chunks:
                if part.message.content:
                    yield part.message.content
                if part.done:
                    done = part.done_reason not in ("length", "error")
            if not done:
                raise Problem("Ollama stopped early. Try a shorter question or another model.")
