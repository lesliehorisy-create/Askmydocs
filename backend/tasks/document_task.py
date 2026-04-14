from __future__ import annotations

from sqlalchemy import select

from backend.chroma_client import get_or_create_collection
from backend.database import SessionLocal
from backend.models import Document
from backend.services.document_service import DocumentService
from backend.services.embedding_service import EmbeddingService


def process_document(document_id: int) -> None:
    db = SessionLocal()
    try:
        document = db.execute(select(Document).where(Document.id == document_id)).scalar_one_or_none()
        if not document:
            return

        document.status = "processing"
        document.error_msg = None
        db.commit()

        doc_service = DocumentService()
        embedding_service = EmbeddingService()

        text = doc_service.extract_text(document.file_path)
        chunks = doc_service.chunk_text(text)

        if not chunks:
            document.status = "failed"
            document.error_msg = "No text extracted from document"
            db.commit()
            return

        embeddings = embedding_service.embed_texts(chunks)

        collection = get_or_create_collection(document.kb_id)
        collection.delete(where={"document_id": document.id})
        ids = [f"doc-{document.id}-chunk-{idx}" for idx in range(len(chunks))]
        metadatas = [
            {
                "document_id": document.id,
                "filename": document.filename,
                "chunk_index": idx,
                "chunk_text": chunk,
            }
            for idx, chunk in enumerate(chunks)
        ]

        collection.add(ids=ids, embeddings=embeddings, documents=chunks, metadatas=metadatas)

        document.status = "ready"
        document.chunk_count = len(chunks)
        document.error_msg = None
        db.commit()
    except Exception as exc:
        document = db.execute(select(Document).where(Document.id == document_id)).scalar_one_or_none()
        if document:
            document.status = "failed"
            document.error_msg = str(exc)
            db.commit()
    finally:
        db.close()
