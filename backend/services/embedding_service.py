from __future__ import annotations

from openai import OpenAI

from backend.config import get_settings

settings = get_settings()


class EmbeddingService:
    def __init__(self) -> None:
        self.client = OpenAI(api_key=settings.embedding_api_key, base_url=settings.embedding_base_url)
        self.model = settings.embedding_model

    def embed_text(self, text: str) -> list[float]:
        response = self.client.embeddings.create(model=self.model, input=text)
        return response.data[0].embedding

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        response = self.client.embeddings.create(model=self.model, input=texts)
        return [item.embedding for item in response.data]
