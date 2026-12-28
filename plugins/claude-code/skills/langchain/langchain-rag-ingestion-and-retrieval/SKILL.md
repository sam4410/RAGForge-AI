---
name: langchain-rag-ingestion-and-retrieval
description: >-
  Production LangChain v1.x document ingestion, all 8 text-splitting strategies, incremental
  SQLRecordManager indexing, Dense+Sparse Hybrid RRF, metadata RBAC/ACL filtering, reranking,
  and RAG architecture implementation mapped to RAGForge's 6D catalogue.
---

# LangChain v1.x RAG Ingestion, Chunking, Embeddings & Retrieval

## 1. Document Ingestion & Streaming (`langchain-core`)
- Prefer streaming `.lazy_load()` over eager `.load()` for large corpora to prevent OOM spikes.
- Always attach mandatory metadata at ingestion time: `source_id`, `source_uri`, `doc_version`, `updated_at`, `tenant_id`, `allowed_principals`, and `page_number` / `section_path`.
- For scanned PDFs or complex tables, route through layout-aware Document Intelligence (`docling` / `pymupdf` — verify local installed versions before pinning).
- Use `SQLRecordManager` + LangChain Indexing API (`index(...)` with `cleanup="incremental"`) for deterministic deduplication and incremental re-indexing.

## 2. Choosing Among the 8 Text Splitters (`langchain-text-splitters>=1.2.0`)
| Corpus Type | Recommended Splitter | Notes |
| --- | --- | --- |
| General enterprise prose | `RecursiveCharacterTextSplitter` | Default baseline (`chunk_size=800–1200`, `overlap=120–180`) |
| Markdown / docs / wikis | `MarkdownHeaderTextSplitter` + recursive | Preserves heading hierarchy in metadata |
| HTML / Confluence exports | `HTMLHeaderTextSplitter` | Retains section structure |
| Source code repos | `RecursiveCharacterTextSplitter.from_language(...)` | AST/syntax-aware boundaries |
| Precision search + rich context | **Parent-Child (Small-to-Big)** | Index 250–400 token child chunks; return 1200–2000 token parents |
| Exact token budget control | `TokenTextSplitter` / `.from_tiktoken_encoder` | Prevents silent embedding truncation |

## 3. Retrieval & Reranking Patterns (Aligned with RAGForge 6D Catalogue)
- **Hybrid Search + RRF:** Combine dense embeddings + sparse BM25/SPLADE (e.g., Qdrant, pgvector+FTS, OpenSearch) whenever queries include acronyms, policy IDs, error codes, or part numbers.
- **Mandatory Retrieval-Time ACL Pre-Filtering:** Push `tenant_id` and `allowed_principals` predicates directly into datastore search filters — never filter unauthorized chunks only in the LLM prompt.
- **Two-Stage Reranking:** Retrieve `top_k=20–30` candidates via hybrid search, then cross-encoder rerank to `top_n=5–8` before context packing (mitigating "lost in the middle").
- **Context Packing & Citations:** Number each chunk `[1]`, `[2]`, ... with source/page metadata; require inline citations and explicit abstention when context does not support the answer.
