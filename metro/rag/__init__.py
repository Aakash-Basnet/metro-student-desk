"""THE KNOWLEDGE BASE: hybrid retrieval-augmented generation (RAG) over student-service pages (the demo pages, demo_pages.py,
until Metropolia allows reading its own public pages) and the student's own data in the app.

    question ─┬─ keyword search (SQLite FTS5, BM25) ─┐
              └─ vector search (embeddings, cosine) ─┴─ reciprocal rank fusion ─ top chunks ─ grounded answer ─ checked citations

Ingestion runs apart from the questions: crawl (ingest.py), clean (clean.py), chunk (chunking.py), index (index.py).
At question time: search.py finds the evidence and answer.py writes the answer from it, or says the evidence is missing.
"""
