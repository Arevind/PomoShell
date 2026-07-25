from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Callable, Iterable


class StudyRag:
    """Local document indexing and retrieval with Chroma + a 768d embedding model."""

    collection_name = "study_sources"

    def __init__(self, database_path: str | Path) -> None:
        self.path = Path(database_path).with_suffix(".chroma")
        self._model = None

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer("BAAI/bge-base-en-v1.5")
        return self._model.encode(texts, normalize_embeddings=True).tolist()

    def _collection(self, reset: bool = False):
        import chromadb
        client = chromadb.PersistentClient(path=str(self.path))
        if reset:
            try:
                client.delete_collection(self.collection_name)
            except Exception:
                pass
        return client.get_or_create_collection(self.collection_name, metadata={"hnsw:space": "cosine"})

    def index(self, paths: Iterable[str], progress: Callable[[int, str], None] | None = None) -> dict[str, int]:
        sources = [Path(value.strip()).expanduser().resolve() for value in paths if value.strip()]
        if not sources:
            raise ValueError("Add at least one PDF, Word, TXT, or Markdown path")
        chunks: list[tuple[str, str, int]] = []
        for number, source in enumerate(sources, start=1):
            if progress:
                progress(5 + int((number - 1) / len(sources) * 35), f"Reading {number}/{len(sources)}: {source.name}")
            if not source.is_file():
                raise ValueError(f"Document not found: {source}")
            text = self._read(source)
            if not text.strip():
                raise ValueError(f"No readable text found in: {source.name}")
            chunks.extend((chunk, str(source), index) for index, chunk in enumerate(self._chunks(text)))
        if progress:
            progress(45, f"Embedding {len(chunks)} chunks with BAAI/bge-base-en-v1.5…")
        collection = self._collection(reset=True)
        texts = [chunk[0] for chunk in chunks]
        collection.add(
            ids=[hashlib.sha256(f"{path}:{index}".encode()).hexdigest() for _, path, index in chunks],
            documents=texts,
            embeddings=self._embed(texts),
            metadatas=[{"source": path, "chunk": index} for _, path, index in chunks],
        )
        if progress:
            progress(100, "Local vector index ready")
        return {"documents": len(sources), "chunks": len(chunks)}

    def retrieve(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        import chromadb
        try:
            collection = self._collection()
            if collection.count() == 0:
                return []
            result = collection.query(query_embeddings=self._embed([query]), n_results=min(limit, collection.count()), include=["documents", "metadatas"])
        except Exception:
            return []
        return [
            {"text": text, "source": Path(meta["source"]).name, "chunk": str(meta["chunk"])}
            for text, meta in zip(result["documents"][0], result["metadatas"][0])
        ]

    @staticmethod
    def _read(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".txt", ".md"}:
            return path.read_text(encoding="utf-8", errors="replace")
        if suffix == ".pdf":
            from pypdf import PdfReader
            return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        if suffix == ".docx":
            from docx import Document
            return "\n".join(paragraph.text for paragraph in Document(path).paragraphs)
        raise ValueError(f"Unsupported document type: {path.suffix}. Use PDF, DOCX, TXT, or MD")

    @staticmethod
    def _chunks(text: str, size: int = 900, overlap: int = 150) -> list[str]:
        clean = " ".join(text.split())
        return [clean[index:index + size] for index in range(0, len(clean), size - overlap) if clean[index:index + size]]
