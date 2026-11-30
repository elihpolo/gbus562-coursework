"""Simple RAG over the fictional reference documents in reference-docs/.

Each markdown file is split into sections at "## " headings (the "# " title is kept in every
section). Sections are embedded with Chroma's default embedder (same as Week 3) in an in-memory
collection, so no database files are written. retrieve() returns the closest sections.
"""

from __future__ import annotations

from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent / "reference-docs"
TOP_K = 3

_collection = None


def load_chunks(docs_dir: Path = DOCS_DIR) -> list[dict]:
    chunks: list[dict] = []
    for path in sorted(docs_dir.glob("*.md")):
        title, section, lines = path.stem, "Overview", []

        def flush() -> None:
            body = " ".join(l.strip() for l in lines if l.strip())
            if body:
                chunks.append({"id": f"{path.stem}-{len(chunks)}", "source": path.name,
                               "section": section, "text": f"{title} - {section}: {body}"})

        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
            elif line.startswith("## "):
                flush()
                section, lines = line[3:].strip(), []
            else:
                lines.append(line)
        flush()
    return chunks


def _get_collection():
    global _collection
    if _collection is None:
        import chromadb
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        chunks = load_chunks()
        if not chunks:
            raise RuntimeError(f"No reference documents found in {DOCS_DIR}.")
        col = chromadb.EphemeralClient().get_or_create_collection(
            "reference_docs", embedding_function=DefaultEmbeddingFunction(), metadata={"hnsw:space": "cosine"})
        col.add(ids=[c["id"] for c in chunks], documents=[c["text"] for c in chunks],
                metadatas=[{"source": c["source"], "section": c["section"]} for c in chunks])
        _collection = col
    return _collection


def retrieve(query: str, k: int = TOP_K) -> list[dict]:
    col = _get_collection()
    res = col.query(query_texts=[query], n_results=min(k, col.count()))
    return [{"source": m["source"], "section": m["section"], "text": d}
            for d, m in zip(res["documents"][0], res["metadatas"][0])]


def format_snippets(hits: list[dict]) -> str:
    return "\n\n".join(f"[{h['source']} / {h['section']}]\n{h['text']}" for h in hits) or "(none)"
