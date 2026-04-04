"""
rag_pipeline.py — RAG pipeline for sports commentary style retrieval using ChromaDB.
"""

import os
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

load_dotenv()


class CommentaryRAG:
    """Build and query a RAG index of real sports commentary transcripts."""

    def __init__(
        self,
        collection_name: str = "sports_commentary",
        persist_directory: str = "data/rag_dataset",
        chunk_size: int = 300,
        chunk_overlap: int = 50,
    ):
        self.collection_name = collection_name
        self.persist_dir = Path(persist_directory)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self._collection = None
        self._client = None
        self._initialized = False

    def _init_chromadb(self):
        if self._initialized:
            return
        try:
            import chromadb
            from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction

            self._client = chromadb.PersistentClient(path=str(self.persist_dir))

            openai_key = os.getenv("OPENAI_API_KEY")
            embedding_fn = None
            if openai_key:
                embedding_fn = OpenAIEmbeddingFunction(
                    api_key=openai_key,
                    model_name="text-embedding-3-small",
                )

            self._collection = self._client.get_or_create_collection(
                name=self.collection_name,
                embedding_function=embedding_fn,
            )
            self._initialized = True
        except ImportError:
            raise ImportError("Run: pip install chromadb")

    def _chunk_text(self, text: str) -> list[str]:
        words = text.split()
        chunks = []
        step = max(1, self.chunk_size - self.chunk_overlap)
        for i in range(0, len(words), step):
            chunk = " ".join(words[i : i + self.chunk_size])
            if chunk.strip():
                chunks.append(chunk)
        return chunks

    def build_index(self, transcripts_folder: str | Path) -> int:
        """Chunk and embed all .txt files in transcripts_folder into ChromaDB."""
        self._init_chromadb()
        folder = Path(transcripts_folder)
        if not folder.exists():
            raise FileNotFoundError(f"Transcripts folder not found: {folder}")

        total_added = 0
        for txt_file in folder.glob("*.txt"):
            text = txt_file.read_text(encoding="utf-8")
            chunks = self._chunk_text(text)
            for i, chunk in enumerate(chunks):
                doc_id = f"{txt_file.stem}_{i}"
                self._collection.upsert(
                    ids=[doc_id],
                    documents=[chunk],
                    metadatas=[{"source": txt_file.name, "chunk_index": i}],
                )
                total_added += 1
        return total_added

    def add_transcript(self, text: str, metadata: Optional[dict] = None) -> int:
        """Add a single transcript string to the index."""
        self._init_chromadb()
        chunks = self._chunk_text(text)
        meta = metadata or {}
        for i, chunk in enumerate(chunks):
            doc_id = f"manual_{abs(hash(text[:50]))}_{i}"
            self._collection.upsert(
                ids=[doc_id],
                documents=[chunk],
                metadatas=[{**meta, "chunk_index": i}],
            )
        return len(chunks)

    def retrieve(self, query: str, top_k: int = 3) -> list[str]:
        """Retrieve the top_k most similar commentary snippets."""
        self._init_chromadb()
        if self._collection.count() == 0:
            return []
        results = self._collection.query(
            query_texts=[query],
            n_results=min(top_k, self._collection.count()),
        )
        return results.get("documents", [[]])[0]

    def count(self) -> int:
        """Return total indexed chunks."""
        self._init_chromadb()
        return self._collection.count()

    def format_context(self, snippets: list[str]) -> str:
        return "\n---\n".join(snippets)
