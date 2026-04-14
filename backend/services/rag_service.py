from __future__ import annotations

import json
import time
from collections.abc import Generator

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.chroma_client import get_or_create_collection
from backend.models import Document, Message, RetrievalLog, Session as ChatSession
from backend.services.embedding_service import EmbeddingService
from backend.services.llm_service import LLMService
from backend.services.memory_service import MemoryService


class RagService:
    system_prompt = (
        "你是一个知识库问答助手。请根据以下参考资料回答用户的问题。"
        "回答时必须在末尾列出引用来源（格式：[来源：文件名，第X段]）。"
        "如果参考资料中没有相关内容，请明确告知用户\"知识库中暂无相关信息\"，不要编造答案。"
    )

    def __init__(self) -> None:
        self.embedding_service = EmbeddingService()
        self.llm_service = LLMService()
        self.memory_service = MemoryService()

    def _build_history_context(self, db: Session, session: ChatSession) -> tuple[str, list[Message]]:
        stmt = (
            select(Message)
            .where(Message.session_id == session.id)
            .order_by(Message.created_at.asc())
        )
        all_messages = list(db.execute(stmt).scalars().all())

        if len(all_messages) <= 20:
            summary = session.summary.strip() if session.summary else ""
            recent_text = "\n".join([f"{m.role}: {m.content}" for m in all_messages])
            if summary:
                text = f"历史摘要:\n{summary}\n\n最近对话:\n{recent_text}"
            else:
                text = recent_text
            return text, all_messages

        to_compress = all_messages[:-6]
        compress_text = "\n".join([f"{m.role}: {m.content}" for m in to_compress])
        summary = self.memory_service.summarize_messages(compress_text)
        session.summary = summary
        db.commit()

        recent = all_messages[-6:]
        recent_text = "\n".join([f"{m.role}: {m.content}" for m in recent])
        merged = f"历史摘要:\n{summary}\n\n最近对话:\n{recent_text}"
        return merged, recent

    def _retrieve(self, kb_id: int, question: str) -> list[dict]:
        query_embedding = self.embedding_service.embed_text(question)
        collection = get_or_create_collection(kb_id)
        result = collection.query(query_embeddings=[query_embedding], n_results=5)

        ids = result.get("ids", [[]])[0]
        documents = result.get("documents", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0]

        rows: list[dict] = []
        for idx, chunk_id in enumerate(ids):
            metadata = metadatas[idx] if idx < len(metadatas) else {}
            rows.append(
                {
                    "id": chunk_id,
                    "document": documents[idx] if idx < len(documents) else "",
                    "metadata": metadata or {},
                    "score": float(distances[idx]) if idx < len(distances) else 0.0,
                }
            )
        return rows

    def _build_context(self, retrieval_rows: list[dict]) -> str:
        if not retrieval_rows:
            return ""
        parts = []
        for item in retrieval_rows:
            meta = item.get("metadata", {})
            filename = meta.get("filename", "unknown")
            chunk_index = int(meta.get("chunk_index", 0)) + 1
            text = item.get("document", "")
            parts.append(f"[来源：{filename}，第{chunk_index}段]\n{text}")
        return "\n\n".join(parts)

    def answer_question(
        self,
        db: Session,
        session_obj: ChatSession,
        question: str,
    ) -> tuple[str, list[dict], float, int, int]:
        start = time.time()

        history_context, _ = self._build_history_context(db, session_obj)
        retrieval_rows = self._retrieve(session_obj.kb_id, question)
        context = self._build_context(retrieval_rows)

        prompt_messages = [
            {"role": "system", "content": f"{self.system_prompt}\n\n参考资料:\n{context or '无'}"},
            {"role": "system", "content": f"会话上下文:\n{history_context or '无'}"},
            {"role": "user", "content": question},
        ]

        answer = self.llm_service.complete(prompt_messages, temperature=0.2)

        sources: list[dict] = []
        for item in retrieval_rows:
            meta = item.get("metadata", {})
            sources.append(
                {
                    "filename": meta.get("filename", "unknown"),
                    "chunk_index": int(meta.get("chunk_index", 0)) + 1,
                    "text": item.get("document", ""),
                    "score": item.get("score", 0.0),
                    "document_id": meta.get("document_id"),
                }
            )

        elapsed_ms = (time.time() - start) * 1000

        user_msg = Message(session_id=session_obj.id, role="user", content=question)
        db.add(user_msg)
        db.flush()

        assistant_msg = Message(
            session_id=session_obj.id,
            role="assistant",
            content=answer,
            sources=sources,
            response_time_ms=elapsed_ms,
        )
        db.add(assistant_msg)
        db.flush()

        if not session_obj.title.strip():
            session_obj.title = question[:50]

        for item in sources:
            retrieval = RetrievalLog(
                message_id=assistant_msg.id,
                document_id=item.get("document_id"),
                chunk_index=int(item.get("chunk_index", 0)),
                chunk_text=item.get("text", ""),
                score=float(item.get("score", 0.0)),
            )
            db.add(retrieval)

        db.commit()

        return answer, sources, elapsed_ms, user_msg.id, assistant_msg.id

    def stream_answer_sse(
        self,
        db: Session,
        session_obj: ChatSession,
        question: str,
    ) -> Generator[str, None, None]:
        start = time.time()

        history_context, _ = self._build_history_context(db, session_obj)
        retrieval_rows = self._retrieve(session_obj.kb_id, question)
        context = self._build_context(retrieval_rows)

        prompt_messages = [
            {"role": "system", "content": f"{self.system_prompt}\n\n参考资料:\n{context or '无'}"},
            {"role": "system", "content": f"会话上下文:\n{history_context or '无'}"},
            {"role": "user", "content": question},
        ]

        sources: list[dict] = []
        for item in retrieval_rows:
            meta = item.get("metadata", {})
            sources.append(
                {
                    "filename": meta.get("filename", "unknown"),
                    "chunk_index": int(meta.get("chunk_index", 0)) + 1,
                    "text": item.get("document", ""),
                    "score": item.get("score", 0.0),
                    "document_id": meta.get("document_id"),
                }
            )

        user_msg = Message(session_id=session_obj.id, role="user", content=question)
        db.add(user_msg)
        db.flush()

        full_answer = ""
        try:
            for chunk in self.llm_service.stream_complete(prompt_messages, temperature=0.2):
                full_answer += chunk
                payload = json.dumps({"type": "delta", "data": chunk}, ensure_ascii=False)
                yield f"data: {payload}\n\n"

            elapsed_ms = (time.time() - start) * 1000
            assistant_msg = Message(
                session_id=session_obj.id,
                role="assistant",
                content=full_answer,
                sources=sources,
                response_time_ms=elapsed_ms,
            )
            db.add(assistant_msg)
            db.flush()

            for item in sources:
                retrieval = RetrievalLog(
                    message_id=assistant_msg.id,
                    document_id=item.get("document_id"),
                    chunk_index=int(item.get("chunk_index", 0)),
                    chunk_text=item.get("text", ""),
                    score=float(item.get("score", 0.0)),
                )
                db.add(retrieval)

            db.commit()

            yield f"data: {json.dumps({'type': 'sources', 'data': sources}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            db.rollback()
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False)}\n\n"

    def delete_document_chunks(self, kb_id: int, document_id: int) -> None:
        collection = get_or_create_collection(kb_id)
        try:
            collection.delete(where={"document_id": document_id})
        except Exception:
            return

    def count_ready_documents(self, db: Session, kb_id: int) -> int:
        stmt = select(Document).where(Document.kb_id == kb_id, Document.status == "ready")
        return len(db.execute(stmt).scalars().all())
