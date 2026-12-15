# M6 - Knowledge and RAG: plan

**Scope.** Index folders the user names into a local knowledge store through the job queue,
retrieve with keyword plus meaning-based search and an explainable re-rank, answer with sources,
respect the workspace boundary, surface contradictions, answer table questions, and measure
retrieval quality on a question set of the user's own.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A document outside the allowed folders leaks into an answer | Medium | High | Indexing only walks configured workspaces and resolves every path; retrieval filters by workspace again at query time |
| The index drifts from the files on disk | High | Medium | Every run hashes files, reindexes only what changed, and deletes documents whose files are gone |
| A crash leaves a half-written document | Medium | High | Each document and its chunks are written in one transaction; a resumed run skips what is already current |
| The full-text index becomes inconsistent | Low | Medium | Chunks are mirrored by triggers and `index/repair` rebuilds FTS from the rows |
| A scanned or binary file poisons the index | Medium | Medium | Unsupported types are recorded with a reason and no text; PDFs are skipped rather than faked |
| Embedding calls cost money unexpectedly | Low | Medium | Embeddings go through the gateway and the call ledger; the local hashing embedder is the default and costs nothing |
| Retrieval looks good on one question and bad on the next | High | Medium | A stored evaluation set with recall@k and MRR, re-runnable after any change |
| Contradictions are silently resolved | Medium | High | Disagreement between the top passages from different files is asked about explicitly, stored, and shown with the answer |
| A confident answer is invented when the documents do not cover it | High | High | A minimum score gate answers "not found" without calling the model at all |

## Assumptions

1. Documents live in the M3 workspaces. The index only ever reads inside them, and retrieval takes an allow-list of workspace names.
2. The knowledge store is SQLite: a `documents` table, a `chunks` table and an FTS5 index kept in sync by triggers.
3. The default embedder is a deterministic local hashing vector (words and bigrams). It needs no provider and no key, and it is what makes the feature work offline.
4. When the user registers a model with `kind = "embedding"` and sets `embedding_model`, vectors come from the gateway instead, with the same retry and cost recording as chat calls.
5. Text, Markdown, reStructuredText, logs, JSON, CSV/TSV, HTML and code files are indexed. PDFs, images and archives are recorded as skipped with a reason.
6. Chunks are about 1200 characters with 200 of overlap, cut on paragraph boundaries.
7. Retrieval fuses FTS5 BM25 and cosine similarity with reciprocal rank fusion, then adds small deterministic bonuses for phrase and title matches. Every result carries its keyword rank, semantic rank, similarity and bonuses.
8. Semantic candidates below a similarity floor are discarded, so a keyword miss does not become a fake match.
9. Indexing is a job (`index.folder`), so it has progress, cancellation, retries and a trace; rebuild is `index.rebuild`.
10. Answers cite passages by number and return the sources as data. If nothing clears the score gate, the answer is "not found" and no model is called.
11. Contradictions are detected by asking the model about the top two passages from different documents, and stored for review rather than silently resolved.
12. Evaluation is a question set with expected paths; a run records recall@k and MRR, so "better or worse than last month" is a number, not an impression.

## What the brief does not tell us

- **What does "meaning-based" mean without a cloud dependency?** A local hashed vector by default; real embeddings when the user configures one. Both are labelled on every chunk.
- **What happens to a scanned chapter?** It is recorded as skipped with "PDF text extraction is not enabled". OCR is out of scope and pretending otherwise would mislead.
- **How are two versions of the same paper handled?** Both are indexed by path; retrieval may return both, and a contradiction check surfaces disagreement instead of choosing.
- **What is a contradiction?** A model judgement on two passages from different files, with a one-sentence explanation, stored for the user to dismiss.
- **What happens when the folder does not answer?** A score gate returns "not found" without a model call, so a confident-sounding invention is not possible.
- **How is "better or worse" measured?** Recall@k and MRR over the user's own questions and expected paths, stored per run.
- **Does a rename reindex?** The old path disappears from the scan and its document is removed; the new path is indexed as a new document.

## Definition of done

- [x] `uv run pytest` covers loaders, chunking, incremental indexing, resume, rebuild, the workspace boundary, hybrid ranking and its explanation, sources, not-found behaviour, contradictions, tables, evaluation and every endpoint, with no live model and no internet.
- [x] `uv run ruff check .` is clean.
- [x] `uv run desktop-assistant kb index workspace` reports indexed, unchanged, skipped, removed and chunks.
- [x] `uv run desktop-assistant kb status` shows documents, chunks, FTS rows and consistency.
- [x] `uv run desktop-assistant kb search "van booked"` shows ranked passages with keyword, semantic and bonus reasons.
- [x] `uv run desktop-assistant kb ask "..."` answers with numbered sources, or says it cannot find it.
- [x] `POST /api/v1/index/scan` runs as a job with progress and cancellation; `/api/v1/index/repair` rebuilds FTS.
- [x] A question about a workspace the assistant may not read returns nothing from it.
- [x] Two documents that disagree produce a stored contradiction, visible at `/api/v1/contradictions`.
- [x] `kb eval` records recall and MRR, and `kb eval-runs` shows the trend.
- [x] `git status --short` shows no database, no indexed content and no key.

## Out of scope for M6

- OCR and PDF text extraction.
- A learned re-ranker or cross-encoder.
- Remote or shared indexes.
- Automatic contradiction resolution (the user decides).
