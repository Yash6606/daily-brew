"""vector_store.py: Lightweight local FAISS vector store powered by fastembed (ONNX).

No PyTorch required!
- Default model: BAAI/bge-small-en-v1.5 (~67 MB, cached after first download).
- Optional multilingual override via env var:
    EMBED_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
- Builds and saves a tiny pre-built index (brew_buddy/kb.index, ~307 KB for 200 entries)
  so recruiters cloning the repo skip document indexing on startup.
"""
import glob
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).parent
INDEX_PATH = BASE_DIR / "kb.index"
IDS_PATH = BASE_DIR / "kb_ids.json"
DEFAULT_EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")


def _load_entries() -> list[dict]:
    entries = []
    for path in sorted(glob.glob(str(BASE_DIR / "kb" / "kb-*.yaml"))):
        raw = Path(path).read_text(encoding="utf-8")
        entry_id = topic = text = ""
        for line in raw.splitlines():
            s = line.strip()
            if s.startswith("- id:"):
                entry_id = s.split(":", 1)[1].strip()
            elif s.startswith("topic:"):
                topic = s.split(":", 1)[1].strip()
            elif s.startswith("text:"):
                text = s.split(":", 1)[1].strip()
        if entry_id and text:
            entries.append({"id": entry_id, "topic": topic, "text": text})
    return entries


def build_index(model_name: str | None = None) -> tuple[int, int]:
    """Embeds all KB entries and saves kb.index + kb_ids.json."""
    import faiss
    import numpy as np
    from fastembed import TextEmbedding

    chosen_model = model_name or DEFAULT_EMBED_MODEL
    entries = _load_entries()
    docs = [f"{e['topic']}: {e['text']}" for e in entries]

    print(f"Embedding {len(docs)} KB entries with {chosen_model} ...")
    embedder = TextEmbedding(model_name=chosen_model)
    vectors = np.array(list(embedder.embed(docs)), dtype="float32")
    faiss.normalize_L2(vectors)

    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)  # Inner product on L2-normalized vectors == cosine similarity
    index.add(vectors)

    faiss.write_index(index, str(INDEX_PATH))
    IDS_PATH.write_text(
        json.dumps(
            {"model": chosen_model, "dim": int(dim), "ids": [e["id"] for e in entries]},
            indent=2,
        ),
        encoding="utf-8",
    )
    size_kb = INDEX_PATH.stat().st_size / 1024
    print(f"Saved {INDEX_PATH} ({size_kb:.1f} KB, dim={dim}, vectors={index.ntotal})")
    return index.ntotal, int(dim)


class FaissRetriever:
    """Lazy-loading FAISS semantic retriever with graceful fallback."""

    def __init__(self, entries_by_id: dict[str, dict], model_name: str | None = None):
        self.entries_by_id = entries_by_id
        self.model_name = model_name or DEFAULT_EMBED_MODEL
        self.index = None
        self.ids: list[str] = []
        self.embedder = None
        self.available = False
        self.error: str | None = None
        self._load_index_metadata()

    def _load_index_metadata(self) -> None:
        if not INDEX_PATH.exists() or not IDS_PATH.exists():
            self.error = "kb.index not found (run: python brew_buddy/vector_store.py)"
            return
        try:
            import faiss

            meta = json.loads(IDS_PATH.read_text(encoding="utf-8"))
            self.ids = meta["ids"]
            self.model_name = meta.get("model", self.model_name)
            self.index = faiss.read_index(str(INDEX_PATH))
            self.available = True
        except Exception as exc:
            self.error = str(exc)
            self.available = False

    def _ensure_embedder(self):
        if self.embedder is None:
            from fastembed import TextEmbedding

            self.embedder = TextEmbedding(model_name=self.model_name)
        return self.embedder

    def retrieve(self, query: str, top_k: int = 8) -> tuple[list[tuple[dict, float]], str | None]:
        """Returns ([(entry, cosine_score), ...], error_or_none)."""
        if not self.available or self.index is None:
            return [], self.error or "FAISS index unavailable"
        try:
            import faiss
            import numpy as np

            embedder = self._ensure_embedder()
            q_vec = np.array(list(embedder.embed([query])), dtype="float32")
            faiss.normalize_L2(q_vec)
            scores, idxs = self.index.search(q_vec, min(top_k, len(self.ids)))
            results = []
            for score, idx in zip(scores[0], idxs[0]):
                if idx < 0 or idx >= len(self.ids):
                    continue
                entry = self.entries_by_id.get(self.ids[idx])
                if entry:
                    results.append((entry, float(score)))
            return results, None
        except Exception as exc:
            return [], str(exc)


if __name__ == "__main__":
    build_index()
