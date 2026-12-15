# ADR-0006 - Local knowledge store, hybrid retrieval and cited answers

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** project author
- **Milestone:** M6

## Context

The assistant has to answer from the user's own files, inside the folders the user allowed, and
keep that knowledge in step with the disk. It must survive a crash mid-import, tell the user when
the documents do not answer, show where an answer came from, surface disagreement instead of
resolving it silently, and let the user tell whether retrieval got better or worse.

## Decisions

1. **The knowledge store lives in the existing SQLite database.** A `documents` table, a `chunks`
   table and an FTS5 table kept in sync by triggers. No vector database, no second service, and the
   keyword side reuses the same FTS5 machinery as M2.
2. **Indexing is a job, one transaction per document.** Files are hashed; unchanged files are
   skipped; a document and its chunks are written atomically. A crash leaves a consistent store and
   the next run resumes rather than starting over. Deleted files have their documents removed.
3. **The local hashing embedder is the default.** It is deterministic, needs no provider and makes
   the feature work offline. When the user registers an embedding model, vectors come from the
   gateway with the same retries and cost ledger; the chunk records which embedder produced it.
4. **Hybrid retrieval with reciprocal rank fusion.** FTS5 BM25 and cosine similarity are fused by
   rank, because their scores are not comparable. Deterministic bonuses for phrase and title matches
   are added after fusion, and every result reports its keyword rank, semantic rank, similarity and
   bonuses. A semantic floor discards weak vector matches so a keyword miss cannot become a fake hit.
5. **The boundary is enforced twice.** Indexing only walks configured workspaces and resolves every
   path; retrieval takes an allow-list and filters in SQL. A document in another workspace is never
   a candidate, not merely hidden at the end.
6. **Unsupported files are recorded, not ignored.** A PDF or an image becomes a document row with
   status `skipped` and a reason. OCR is out of scope; saying so is better than indexing noise.
7. **Answers carry sources, and absence is a valid answer.** Passages are numbered in the prompt and
   returned as structured sources. If nothing clears the score gate, the service returns "not found"
   without calling the model, which removes the most expensive failure mode.
8. **Contradictions are asked about, stored and shown.** When the top two passages come from
   different documents, the model is asked whether they disagree and why. The result is a row the
   user can review or dismiss, not a silent choice.
9. **Quality is measured, not asserted.** A question set with expected paths is stored; a run
   computes recall@k and MRR and records the result, so a change to chunking, fusion or embeddings
   can be judged against the previous run.

## Alternatives considered

### Storage and vectors

| Option | Why not |
| --- | --- |
| A vector database (Chroma, Qdrant) | Another service and dependency for a personal folder; the ground rules favour one local store |
| Vectors in memory only | Lost on restart; the brief expects an index that survives |
| A separate SQLite file | Splits transactions from the documents and complicates backup |
| SQLite tables plus FTS5, vectors as JSON | Chosen: one file, transactional, inspectable, fast enough for a personal corpus |

### Embeddings

| Option | Why not |
| --- | --- |
| `sentence-transformers` | A large dependency and a model download; the runtime already carries LangChain but not a torch stack |
| Provider-only embeddings | Fails offline and needs a key before any indexing can happen |
| Local hashing by default, gateway when configured | Chosen: works offline, improves when the user pays for embeddings, cost stays visible |

### Ranking

| Option | Why not |
| --- | --- |
| Keyword only | Misses paraphrases, which is half the point of the milestone |
| Vector only | Misses exact names and numbers, and is opaque |
| LLM re-ranking of every candidate | A model call per passage; slow and expensive for a local tool |
| RRF plus deterministic, explained bonuses | Chosen: cheap, predictable, and the user can see why a passage ranked where it did |

### Contradictions

| Option | Why not |
| --- | --- |
| Resolve automatically | Silently choosing a side is exactly what the brief warns against |
| Never detect | Two versions of a paper would produce a confident, arbitrary answer |
| Ask the model about the top pair, store the result | Chosen: bounded cost, visible to the user, dismissable |

## Consequences

**Positive**

- One database holds documents, chunks, vectors and evaluation runs; a backup copies everything.
- A crash during import costs one document, not the folder.
- The boundary is enforced at both ends, so a mistake in one layer does not leak files.
- Every answer can be traced to passages, and every ranking to a reason.
- "Is it better?" has a stored number.

**Negative**

- Cosine over JSON vectors in Python is linear in the corpus; fine for thousands of chunks, not
  millions.
- The hashing embedder is lexical in disguise; it fuses well with FTS but does not understand
  synonyms. Real embeddings are the upgrade path and cost money.
- Contradiction detection is a single model judgement on one pair, so it can miss or over-report.
- PDFs and scans are skipped, which the user must be told about.
- An evaluation set is only as good as its questions; a small set can be overfitted.

## Follow-ups

- M7: the research assistant uses the contradiction list and the evaluation trend as long-term
  memory inputs.
- Later: OCR, PDF text extraction, a cross-encoder re-ranker, and incremental vector indexes.
