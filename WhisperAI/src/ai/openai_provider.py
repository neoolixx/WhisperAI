from openai import AsyncOpenAI

from src.core.config import Problem


class OpenAI:
    def __init__(self, key):
        self.key = key

    def client(self):
        return AsyncOpenAI(api_key=self.key, base_url="https://api.openai.com/v1",
                           timeout=60, max_retries=0)

    async def models(self):
        async with self.client() as client:
            return [item.id async for item in client.models.list()]

    async def stream(self, model, instructions, text):
        async with self.client() as client:
            events = await client.responses.create(
                model=model, instructions=instructions, input=text, stream=True, store=False
            )
            complete = False
            async for event in events:
                if event.type in ("response.output_text.delta", "response.refusal.delta"):
                    yield event.delta
                elif event.type == "response.completed":
                    complete = True
                elif event.type in ("error", "response.failed", "response.incomplete"):
                    break
            if not complete:
                raise Problem("The response was interrupted. Please retry.")
