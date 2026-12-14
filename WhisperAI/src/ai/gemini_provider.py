from contextlib import asynccontextmanager

from google import genai
from google.genai import types

from src.core.config import Problem


class Gemini:
    def __init__(self, key):
        self.key = key

    @asynccontextmanager
    async def client(self):
        client = genai.Client(
            api_key=self.key, vertexai=False,
            http_options=types.HttpOptions(
                base_url="https://generativelanguage.googleapis.com", timeout=60000
            ),
        )
        try:
            async with client.aio as api:
                yield api
        finally:
            client.close()

    async def models(self):
        async with self.client() as client:
            items = await client.models.list()
            return [m.name.removeprefix("models/") async for m in items
                    if m.name and "generateContent" in (m.supported_actions or [])]

    async def stream(self, model, instructions, text):
        async with self.client() as client:
            chunks = await client.models.generate_content_stream(
                model=model, contents=text,
                config=types.GenerateContentConfig(system_instruction=instructions),
            )
            finished = False
            async for chunk in chunks:
                if chunk.text:
                    yield chunk.text
                if chunk.candidates and chunk.candidates[0].finish_reason:
                    finished = chunk.candidates[0].finish_reason == types.FinishReason.STOP
            if not finished:
                raise Problem("Gemini stopped early. Try rephrasing or shortening the request.")
