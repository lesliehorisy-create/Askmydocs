from __future__ import annotations

import time

import chromadb
from chromadb.api.models.Collection import Collection
from chromadb.config import Settings as ChromaSettings

from backend.config import get_settings

settings = get_settings()

_chroma_client = None


def get_chroma_client():
    global _chroma_client
    if _chroma_client is not None:
        return _chroma_client

    last_error: Exception | None = None
    for _ in range(10):
        try:
            _chroma_client = chromadb.HttpClient(
                host=settings.chroma_host,
                port=settings.chroma_port,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            return _chroma_client
        except Exception as exc:
            last_error = exc
            time.sleep(1)

    raise RuntimeError(f"Could not connect to Chroma server: {last_error}")


def collection_name(kb_id: int) -> str:
    return f"kb_{kb_id}"


def get_or_create_collection(kb_id: int) -> Collection:
    return get_chroma_client().get_or_create_collection(name=collection_name(kb_id))


def delete_collection(kb_id: int) -> None:
    name = collection_name(kb_id)
    try:
        get_chroma_client().delete_collection(name)
    except Exception:
        return
