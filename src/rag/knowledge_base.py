"""LangChain RAG Knowledge Base manager supporting .md, .txt, .docx, .pdf and YAML frontmatter hard filtering."""

from __future__ import annotations

import hashlib
import json
import math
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
TOKEN_RE = re.compile(r"[\w\u00C0-\u024F\u1E00-\u1EFF]+", re.UNICODE)

# Domain query expansion dictionary (Agentic RAG Step 1: Query Rewrite)
QUERY_SYNONYMS: Dict[str, str] = {
    "ngoại lai": "outlier outliers iqr boxplot zscore attention_tag",
    "làm sạch": "cleaning clean null missing duplicate abs_value median mean mode",
    "ngày": "dimdate date yearmonth yearmonthsort dayofweek",
    "mối quan hệ": "model relationship cardinality one-side many-side active single",
    "từ điển": "data dictionary power bi data type whole number fixed decimal",
    "biểu đồ": "eda heatmap bar line boxplot combo chart",
    "chỉ số": "kpi dax measure formula derived",
    "lương": "salary payroll executive attention_tag",
}


def _tokenize_bm25(text: str) -> List[str]:
    return [t.lower() for t in TOKEN_RE.findall(text or "") if len(t) >= 2]


def _expand_query_agentic(query: str) -> str:
    low = (query or "").lower()
    extras = [syn for trigger, syn in QUERY_SYNONYMS.items() if trigger in low]
    return f"{query} {' '.join(extras)}".strip() if extras else query


class _BM25Index:
    """Lightweight pure-Python BM25 lexical index for Hybrid Search (Vector + BM25 RRF)."""

    def __init__(self, docs: List[Document], k1: float = 1.5, b: float = 0.75) -> None:
        self.docs = docs
        self.k1 = k1
        self.b = b
        self.doc_tokens: List[List[str]] = [_tokenize_bm25(d.page_content) for d in docs]
        self.doc_lens: List[int] = [len(toks) for toks in self.doc_tokens]
        self.avgdl: float = (sum(self.doc_lens) / len(self.doc_lens)) if self.doc_lens else 1.0
        self.df: Dict[str, int] = {}
        self.tf_list: List[Dict[str, int]] = []
        for toks in self.doc_tokens:
            tf: Dict[str, int] = {}
            for t in toks:
                tf[t] = tf.get(t, 0) + 1
            self.tf_list.append(tf)
            for t in tf:
                self.df[t] = self.df.get(t, 0) + 1

    def score_all(self, query: str) -> List[float]:
        n_docs = len(self.docs)
        if n_docs == 0:
            return []
        q_tokens = _tokenize_bm25(query)
        scores = [0.0] * n_docs
        for qt in q_tokens:
            df_t = self.df.get(qt, 0)
            if df_t == 0:
                continue
            idf = math.log((n_docs - df_t + 0.5) / (df_t + 0.5) + 1.0)
            for idx, tf_map in enumerate(self.tf_list):
                f = tf_map.get(qt, 0)
                if f == 0:
                    continue
                dl = self.doc_lens[idx]
                denom = f + self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
                scores[idx] += idf * (f * (self.k1 + 1.0)) / max(denom, 1e-9)
        return scores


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
        self._chunks_cache: List[Document] = []
        self._bm25: _BM25Index | None = None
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
                    self._sync_bm25_from_vectorstore()
                    return {
                        "status": "loaded_cached",
                        "chunks": meta.get("chunks", 0),
                        "files": meta.get("files", 0),
                        "domains": meta.get("domains", []),
                        "embedding_backend": self._embedding_backend_name,
                        "retrieval_engine": "Hybrid BM25 + Vector (RRF) + Reranker",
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
        self._chunks_cache = list(chunks)
        self._bm25 = _BM25Index(self._chunks_cache)
        return {
            "status": "rebuilt",
            "chunks": len(chunks),
            "files": len(raw_docs),
            "domains": domains,
            "embedding_backend": self._embedding_backend_name,
            "retrieval_engine": "Hybrid BM25 + Vector (RRF) + Reranker",
        }

    def _sync_bm25_from_vectorstore(self) -> None:
        if self._vectorstore is None:
            self._chunks_cache = []
            self._bm25 = None
            return
        store_dict = getattr(self._vectorstore, "store", {}) or {}
        docs: List[Document] = []
        for entry in store_dict.values():
            if isinstance(entry, dict) and "text" in entry:
                docs.append(Document(page_content=entry["text"], metadata=entry.get("metadata", {})))
        self._chunks_cache = docs
        self._bm25 = _BM25Index(docs)

    def ensure_ready(self) -> InMemoryVectorStore:
        if self._vectorstore is None:
            self.build_index(force=False)
        if self._bm25 is None and self._vectorstore is not None:
            self._sync_bm25_from_vectorstore()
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
        """Agentic Hybrid RAG Search:
        1. Query Rewrite / Synonym expansion
        2. Hard Metadata Filtering (`domain` & `applies_to`)
        3. Hybrid Vector Similarity + BM25 Lexical Search fused via Reciprocal Rank Fusion (RRF)
        4. Lightweight Reranking (exact token match + domain specificity boost) & Relevance Grading.
        """
        vs = self.ensure_ready()
        filter_fn = self._build_filter_fn(
            domain=domain,
            applies_to=applies_to,
            include_global=include_global,
        )
        expanded_q = _expand_query_agentic(query)
        pool_k = max(k * 3, 12)

        try:
            vec_hits = vs.similarity_search_with_score(expanded_q, k=pool_k, filter=filter_fn)
        except Exception:
            self.prefer_remote_embeddings = False
            self.build_index(force=True)
            assert self._vectorstore is not None
            vec_hits = self._vectorstore.similarity_search_with_score(expanded_q, k=pool_k, filter=filter_fn)

        # Build BM25 lexical candidates respecting the EXACT same hard filter
        bm25_ranked: List[Tuple[Document, float]] = []
        if self._bm25 is not None and self._chunks_cache:
            bm25_scores = self._bm25.score_all(expanded_q)
            scored_pairs = []
            for doc, bscore in zip(self._chunks_cache, bm25_scores):
                if filter_fn is not None and not filter_fn(doc):
                    continue
                if bscore > 0:
                    scored_pairs.append((doc, bscore))
            scored_pairs.sort(key=lambda x: x[1], reverse=True)
            bm25_ranked = scored_pairs[:pool_k]

        # Fuse Vector + BM25 using Reciprocal Rank Fusion (RRF, k=60) + Rerank boost
        rrf_k = 60.0
        fused: Dict[str, Dict[str, Any]] = {}
        raw_q_tokens = set(_tokenize_bm25(query))
        target_dom = (domain or "").strip().lower()

        def _doc_key(d: Document) -> str:
            return hashlib.md5(d.page_content.encode("utf-8", errors="ignore")).hexdigest()

        for rank, (doc, vscore) in enumerate(vec_hits, start=1):
            dk = _doc_key(doc)
            fused[dk] = {
                "doc": doc,
                "rrf": 1.0 / (rrf_k + rank),
                "vec_score": float(vscore),
                "bm25_score": 0.0,
            }

        for rank, (doc, bscore) in enumerate(bm25_ranked, start=1):
            dk = _doc_key(doc)
            if dk not in fused:
                fused[dk] = {
                    "doc": doc,
                    "rrf": 1.0 / (rrf_k + rank),
                    "vec_score": 0.0,
                    "bm25_score": float(bscore),
                }
            else:
                fused[dk]["rrf"] += 1.0 / (rrf_k + rank)
                fused[dk]["bm25_score"] = float(bscore)

        # Rerank: reward exact keyword coverage + exact department domain match
        final_ranked: List[Tuple[Document, float]] = []
        for entry in fused.values():
            doc = entry["doc"]
            content_low = doc.page_content.lower()
            exact_hits = sum(1 for t in raw_q_tokens if t in content_low)
            coverage = (exact_hits / max(len(raw_q_tokens), 1)) if raw_q_tokens else 0.0
            doc_dom = str((doc.metadata or {}).get("domain", "global")).lower()
            domain_boost = 0.012 if (target_dom and doc_dom == target_dom) else 0.0

            combined = entry["rrf"] * (1.0 + 0.65 * coverage) + domain_boost
            # Normalize to readable 0..1 relevance score
            norm_score = min(0.999, round(combined * 18.0, 4))
            grade = "high" if norm_score >= 0.45 else ("medium" if norm_score >= 0.25 else "low")
            enriched_meta = dict(doc.metadata or {})
            enriched_meta["retrieval_mode"] = "hybrid_bm25_vector_rrf"
            enriched_meta["relevance_grade"] = grade
            final_ranked.append((Document(page_content=doc.page_content, metadata=enriched_meta), norm_score))

        final_ranked.sort(key=lambda x: x[1], reverse=True)
        return final_ranked[:k]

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
