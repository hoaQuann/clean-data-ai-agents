"""LangChain RAG Knowledge Base manager with persistent vector store."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import List, Tuple

from langchain_core.documents import Document
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.config import settings
from src.llm.factory import LocalHashEmbeddings, get_embeddings


class KnowledgeBaseRAG:
    """Persistent LangChain RAG retriever over markdown/text domain docs."""

    def __init__(
        self,
        kb_dir: Path | None = None,
        store_dir: Path | None = None,
        prefer_remote_embeddings: bool = True,
    ) -> None:
        self.kb_dir = kb_dir or settings.knowledge_base_path
        self.store_dir = store_dir or settings.vectorstore_path
        self.prefer_remote_embeddings = prefer_remote_embeddings
        self.index_file = self.store_dir / "kb_vectorstore.json"
        self.meta_file = self.store_dir / "kb_meta.json"
        self._vectorstore: InMemoryVectorStore | None = None
        self._embedding_backend_name: str = ""

    def _compute_kb_fingerprint(self) -> str:
        hasher = hashlib.sha256()
        if not self.kb_dir.exists():
            return hasher.hexdigest()
        for path in sorted(self.kb_dir.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
                stat = path.stat()
                hasher.update(f"{path.relative_to(self.kb_dir)}:{stat.st_size}:{int(stat.st_mtime)}".encode("utf-8"))
        return hasher.hexdigest()

    def _load_raw_documents(self) -> List[Document]:
        docs: List[Document] = []
        if not self.kb_dir.exists():
            return docs
        for path in sorted(self.kb_dir.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
                text = path.read_text(encoding="utf-8", errors="replace").strip()
                if not text:
                    continue
                docs.append(
                    Document(
                        page_content=text,
                        metadata={
                            "source": str(path.relative_to(self.kb_dir)),
                            "filename": path.name,
                        },
                    )
                )
        return docs

    def _get_embeddings_instance(self):
        emb = get_embeddings(prefer_remote=self.prefer_remote_embeddings)
        self._embedding_backend_name = emb.__class__.__name__
        return emb

    def build_index(self, force: bool = False) -> dict:
        """Build or reload the persistent LangChain InMemoryVectorStore."""
        self.store_dir.mkdir(parents=True, exist_ok=True)
        current_fp = self._compute_kb_fingerprint()
        embeddings = self._get_embeddings_instance()

        if not force and self.index_file.exists() and self.meta_file.exists():
            try:
                meta = json.loads(self.meta_file.read_text(encoding="utf-8"))
                if (
                    meta.get("fingerprint") == current_fp
                    and meta.get("embedding_backend") == self._embedding_backend_name
                ):
                    self._vectorstore = InMemoryVectorStore.load(
                        str(self.index_file), embedding=embeddings
                    )
                    return {
                        "status": "loaded_cached",
                        "chunks": meta.get("chunks", 0),
                        "files": meta.get("files", 0),
                        "embedding_backend": self._embedding_backend_name,
                    }
            except Exception:
                pass

        raw_docs = self._load_raw_documents()
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=900,
            chunk_overlap=150,
            separators=["\n## ", "\n### ", "\n\n", "\n", " ", ""],
        )
        chunks = splitter.split_documents(raw_docs)

        # Build vectorstore; if remote embedding call fails (network/key), fallback cleanly to LocalHashEmbeddings
        try:
            vs = InMemoryVectorStore(embedding=embeddings)
            if chunks:
                vs.add_documents(chunks)
        except Exception:
            fallback_emb = LocalHashEmbeddings()
            self._embedding_backend_name = fallback_emb.__class__.__name__
            vs = InMemoryVectorStore(embedding=fallback_emb)
            if chunks:
                vs.add_documents(chunks)

        vs.dump(str(self.index_file))
        self.meta_file.write_text(
            json.dumps(
                {
                    "fingerprint": current_fp,
                    "chunks": len(chunks),
                    "files": len(raw_docs),
                    "embedding_backend": self._embedding_backend_name,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        self._vectorstore = vs
        return {
            "status": "rebuilt",
            "chunks": len(chunks),
            "files": len(raw_docs),
            "embedding_backend": self._embedding_backend_name,
        }

    def ensure_ready(self) -> InMemoryVectorStore:
        if self._vectorstore is None:
            self.build_index(force=False)
        assert self._vectorstore is not None
        return self._vectorstore

    def search(self, query: str, k: int = 4) -> List[Tuple[Document, float]]:
        """Retrieve top-k relevant knowledge chunks with similarity scores."""
        vs = self.ensure_ready()
        try:
            return vs.similarity_search_with_score(query, k=k)
        except Exception:
            # Fallback rebuild with local embeddings if remote query embedding fails
            self.prefer_remote_embeddings = False
            self.build_index(force=True)
            assert self._vectorstore is not None
            return self._vectorstore.similarity_search_with_score(query, k=k)

    def add_document_file(self, filename: str, content: str) -> dict:
        """Save a new markdown/text document into knowledge_base/ and reindex."""
        self.kb_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(filename).name
        if not safe_name.lower().endswith((".md", ".txt")):
            safe_name = f"{safe_name}.md"
        target = self.kb_dir / safe_name
        target.write_text(content, encoding="utf-8")
        info = self.build_index(force=True)
        info["saved_file"] = str(target)
        return info

    def list_documents(self) -> List[str]:
        if not self.kb_dir.exists():
            return []
        return sorted(
            str(p.relative_to(self.kb_dir))
            for p in self.kb_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in {".md", ".txt"}
        )


_kb_singleton: KnowledgeBaseRAG | None = None


def get_knowledge_base() -> KnowledgeBaseRAG:
    global _kb_singleton
    if _kb_singleton is None:
        _kb_singleton = KnowledgeBaseRAG()
    return _kb_singleton
