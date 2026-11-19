"""LangChain RAG Knowledge Base manager supporting .md, .txt, .docx, .pdf and YAML frontmatter hard filtering."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml
from docx import Document as DocxDocument
from langchain_core.documents import Document
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from src.config import settings
from src.llm.factory import LocalHashEmbeddings, get_embeddings

SUPPORTED_EXTENSIONS = {".md", ".txt", ".docx", ".pdf"}
FRONTMATTER_RE = re.compile(r"^\s*---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)


def _normalize_str_list(val: Any, default: List[str]) -> List[str]:
    if val is None:
        return list(default)
    if isinstance(val, str):
        items = [x.strip().lower() for x in val.split(",") if x.strip()]
        return items or list(default)
    if isinstance(val, (list, tuple, set)):
        items = [str(x).strip().lower() for x in val if str(x).strip()]
        return items or list(default)
    return list(default)


def parse_yaml_frontmatter(raw_text: str) -> Tuple[Dict[str, Any], str]:
    """Parse optional YAML frontmatter (`--- ... ---`) at the top of a document."""
    match = FRONTMATTER_RE.match(raw_text or "")
    if not match:
        return {}, (raw_text or "").strip()

    yaml_block = match.group(1)
    body = raw_text[match.end() :].strip()
    try:
        parsed = yaml.safe_load(yaml_block)
        if isinstance(parsed, dict):
            return parsed, body
    except Exception:
        pass
    return {}, (raw_text or "").strip()


def _extract_docx_text(path: Path) -> str:
    """Extract Word (.docx) paragraphs (preserving headings as Markdown) and tables."""
    doc = DocxDocument(str(path))
    blocks: List[str] = []

    # Preserve document order across paragraphs and tables via underlying XML body children
    para_map = {p._element: p for p in doc.paragraphs}
    table_map = {t._element: t for t in doc.tables}

    for child in doc.element.body:
        if child in para_map:
            p = para_map[child]
            text = (p.text or "").strip()
            if not text:
                continue
            style_name = (p.style.name if p.style else "").lower()
            if "heading 1" in style_name or style_name == "title":
                blocks.append(f"# {text}")
            elif "heading 2" in style_name:
                blocks.append(f"## {text}")
            elif "heading 3" in style_name:
                blocks.append(f"### {text}")
            else:
                blocks.append(text)
        elif child in table_map:
            tbl = table_map[child]
            rows_data = []
            for row in tbl.rows:
                cells = [c.text.strip().replace("\n", " ").replace("|", "\\|") for c in row.cells]
                if any(cells):
                    rows_data.append(cells)
            if rows_data:
                header = "| " + " | ".join(rows_data[0]) + " |"
                sep = "| " + " | ".join("---" for _ in rows_data[0]) + " |"
                md_rows = [header, sep] + [
                    "| " + " | ".join(r[: len(rows_data[0])]) + " |" for r in rows_data[1:]
                ]
                blocks.append("\n".join(md_rows))

    return "\n\n".join(blocks).strip()


def _extract_pdf_text(path: Path) -> str:
    """Extract text from PDF (.pdf) page by page using pypdf."""
    reader = PdfReader(str(path))
    pages: List[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if txt:
            pages.append(f"## Trang {idx}\n{txt}" if idx > 1 else txt)
    return "\n\n".join(pages).strip()


def _extract_file_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".md", ".txt"}:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    if ext == ".docx":
        return _extract_docx_text(path)
    if ext == ".pdf":
        return _extract_pdf_text(path)
    return ""


def _infer_domain_from_path(rel_path: Path) -> str:
    """If document sits in `knowledge_base/<department>/file.pdf`, use `<department>` as domain."""
    if len(rel_path.parts) >= 2:
        folder = re.sub(r"[^a-z0-9_-]+", "_", rel_path.parts[0].strip().lower()).strip("_")
        if folder:
            return folder
    return "global"


def _infer_title(body: str, fallback_stem: str) -> str:
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return fallback_stem


class KnowledgeBaseRAG:
    """Persistent LangChain RAG retriever supporting .md/.txt/.docx/.pdf & hard metadata filtering."""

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

    def _iter_kb_files(self) -> List[Path]:
        if not self.kb_dir.exists():
            return []
        return sorted(
            p
            for p in self.kb_dir.rglob("*")
            if p.is_file()
            and not p.name.startswith("~$")  # ignore temporary Word lock files
            and p.suffix.lower() in SUPPORTED_EXTENSIONS
        )

    def _compute_kb_fingerprint(self) -> str:
        hasher = hashlib.sha256()
        hasher.update(b"kb_schema_v2_multiformat_yaml")
        for path in self._iter_kb_files():
            stat = path.stat()
            rel = path.relative_to(self.kb_dir).as_posix()
            hasher.update(f"{rel}:{stat.st_size}:{int(stat.st_mtime)}".encode("utf-8"))
        return hasher.hexdigest()

    def _load_raw_documents(self) -> Tuple[List[Document], List[Dict[str, Any]]]:
        docs: List[Document] = []
        catalog: List[Dict[str, Any]] = []

        for path in self._iter_kb_files():
            try:
                raw_text = _extract_file_text(path)
            except Exception:
                continue
            if not raw_text:
                continue

            rel_path = path.relative_to(self.kb_dir)
            fm, body = parse_yaml_frontmatter(raw_text)
            if not body:
                continue

            folder_domain = _infer_domain_from_path(rel_path)
            domain = str(fm.get("domain") or folder_domain).strip().lower() or "global"
            applies_to = _normalize_str_list(fm.get("applies_to"), default=["all"])
            datasets = _normalize_str_list(fm.get("datasets"), default=[])
            tags = _normalize_str_list(fm.get("tags"), default=[])
            title = str(fm.get("title") or _infer_title(body, path.stem)).strip()

            meta = {
                "source": rel_path.as_posix(),
                "filename": path.name,
                "file_type": path.suffix.lower().lstrip("."),
                "title": title,
                "domain": domain,
                "applies_to": applies_to,
                "datasets": datasets,
                "tags": tags,
            }
            docs.append(Document(page_content=body, metadata=meta))
            catalog.append(meta)

        return docs, catalog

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
                        "domains": meta.get("domains", []),
                        "embedding_backend": self._embedding_backend_name,
                    }
            except Exception:
                pass

        raw_docs, catalog = self._load_raw_documents()
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=900,
            chunk_overlap=150,
            separators=["\n## ", "\n### ", "\n\n", "\n", " ", ""],
        )
        raw_chunks = splitter.split_documents(raw_docs)

        # Prefix each chunk with a compact metadata header so vector & LLM both see domain/scope
        chunks: List[Document] = []
        for ch in raw_chunks:
            m = ch.metadata
            header = (
                f"[Domain: {m.get('domain', 'global')} | "
                f"Applies to: {', '.join(m.get('applies_to', ['all']))} | "
                f"Title: {m.get('title', '')} | "
                f"Source: {m.get('source', '')}]\n"
            )
            chunks.append(Document(page_content=header + ch.page_content, metadata=dict(m)))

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

        domains = sorted({item["domain"] for item in catalog})
        vs.dump(str(self.index_file))
        self.meta_file.write_text(
            json.dumps(
                {
                    "fingerprint": current_fp,
                    "chunks": len(chunks),
                    "files": len(raw_docs),
                    "domains": domains,
                    "catalog": catalog,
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
            "domains": domains,
            "embedding_backend": self._embedding_backend_name,
        }

    def ensure_ready(self) -> InMemoryVectorStore:
        if self._vectorstore is None:
            self.build_index(force=False)
        assert self._vectorstore is not None
        return self._vectorstore

    @staticmethod
    def _build_filter_fn(
        domain: str = "",
        applies_to: str = "",
        include_global: bool = True,
    ) -> Optional[Callable[[Document], bool]]:
        target_domain = (domain or "").strip().lower()
        target_applies = (applies_to or "").strip().lower()
        if not target_domain and not target_applies:
            return None

        def _predicate(doc: Document) -> bool:
            meta = doc.metadata or {}
            if target_domain:
                doc_dom = str(meta.get("domain", "global")).strip().lower()
                allowed_domains = {target_domain}
                if include_global:
                    allowed_domains.add("global")
                if doc_dom not in allowed_domains:
                    return False

            if target_applies:
                doc_applies = _normalize_str_list(meta.get("applies_to"), default=["all"])
                if "all" not in doc_applies and target_applies not in doc_applies:
                    return False

            return True

        return _predicate

    def search(
        self,
        query: str,
        k: int = 4,
        domain: str = "",
        applies_to: str = "",
        include_global: bool = True,
    ) -> List[Tuple[Document, float]]:
        """Retrieve top-k relevant chunks with optional hard filtering by `domain` and `applies_to`."""
        vs = self.ensure_ready()
        filter_fn = self._build_filter_fn(
            domain=domain,
            applies_to=applies_to,
            include_global=include_global,
        )
        try:
            return vs.similarity_search_with_score(query, k=k, filter=filter_fn)
        except Exception:
            self.prefer_remote_embeddings = False
            self.build_index(force=True)
            assert self._vectorstore is not None
            return self._vectorstore.similarity_search_with_score(query, k=k, filter=filter_fn)

    def add_document_file(self, filename: str, content: str, domain: str = "") -> dict:
        """Save a new markdown/text document into knowledge_base/ (optionally under `<domain>/`) and reindex."""
        self.kb_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(filename).name
        if not safe_name.lower().endswith((".md", ".txt")):
            safe_name = f"{safe_name}.md"

        dom = re.sub(r"[^a-z0-9_-]+", "_", (domain or "").strip().lower()).strip("_")
        target_dir = (self.kb_dir / dom) if (dom and dom != "global") else self.kb_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / safe_name
        target.write_text(content, encoding="utf-8")
        info = self.build_index(force=True)
        info["saved_file"] = str(target)
        return info

    def add_uploaded_binary_file(self, filename: str, data_bytes: bytes, domain: str = "") -> dict:
        """Save an uploaded .md/.txt/.docx/.pdf file into knowledge_base/ (or `<domain>/`) and reindex."""
        self.kb_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(filename).name
        ext = Path(safe_name).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Định dạng `{ext}` không được hỗ trợ. Chỉ hỗ trợ: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
            )

        dom = re.sub(r"[^a-z0-9_-]+", "_", (domain or "").strip().lower()).strip("_")
        target_dir = (self.kb_dir / dom) if (dom and dom != "global") else self.kb_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / safe_name
        target.write_bytes(data_bytes)
        info = self.build_index(force=True)
        info["saved_file"] = str(target)
        return info

    def list_documents(self) -> List[str]:
        return [p.relative_to(self.kb_dir).as_posix() for p in self._iter_kb_files()]

    def list_documents_detailed(self) -> List[Dict[str, Any]]:
        self.ensure_ready()
        if self.meta_file.exists():
            try:
                meta = json.loads(self.meta_file.read_text(encoding="utf-8"))
                catalog = meta.get("catalog", [])
                if isinstance(catalog, list) and catalog:
                    return catalog
            except Exception:
                pass
        _, catalog = self._load_raw_documents()
        return catalog

    def list_domains(self) -> List[str]:
        detailed = self.list_documents_detailed()
        return sorted({str(item.get("domain", "global")) for item in detailed})


_kb_singleton: KnowledgeBaseRAG | None = None


def get_knowledge_base() -> KnowledgeBaseRAG:
    global _kb_singleton
    if _kb_singleton is None:
        _kb_singleton = KnowledgeBaseRAG()
    return _kb_singleton
