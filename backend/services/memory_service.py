from __future__ import annotations

from backend.services.llm_service import LLMService


class MemoryService:
    def __init__(self) -> None:
        self.llm = LLMService()

    def summarize_messages(self, conversation_text: str) -> str:
        prompt = [
            {
                "role": "system",
                "content": "你是对话摘要助手。请将以下历史问答压缩为简洁摘要，保留关键事实、约束、结论和未解决问题。",
            },
            {"role": "user", "content": conversation_text},
        ]
        return self.llm.complete(prompt, temperature=0.1)
