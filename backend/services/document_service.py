from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader


class DocumentService:
    allowed_extensions = {".pdf", ".md", ".txt"}

    def extract_text(self, file_path: str) -> str:
        path = Path(file_path)
        suffix = path.suffix.lower()
        if suffix not in self.allowed_extensions:
            raise ValueError(f"Unsupported file format: {suffix}")

        if suffix == ".pdf":
            reader = PdfReader(file_path)
            pages = [page.extract_text() or "" for page in reader.pages]
            return "\n".join(pages).strip()

        return path.read_text(encoding="utf-8", errors="ignore").strip()

    def chunk_text(self, text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
        if not text:
            return []

        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        chunks: list[str] = []
        current = ""

        for paragraph in paragraphs:
            candidate = paragraph if not current else f"{current}\n\n{paragraph}"
            if len(candidate) <= chunk_size:
                current = candidate
                continue

            if current:
                chunks.append(current)
                tail = current[-overlap:] if overlap > 0 and len(current) > overlap else current
                current = f"{tail}\n\n{paragraph}" if tail else paragraph
                if len(current) <= chunk_size:
                    continue

            start = 0
            while start < len(paragraph):
                end = start + chunk_size
                part = paragraph[start:end]
                if part:
                    chunks.append(part)
                if end >= len(paragraph):
                    break
                start = end - overlap
            current = ""

        if current:
            chunks.append(current)

        return [chunk.strip() for chunk in chunks if chunk.strip()]
