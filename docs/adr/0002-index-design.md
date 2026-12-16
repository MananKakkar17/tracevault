# ADR 0002: Index design

Status: accepted (step 1.5)

## Decisions

1. **One collection per embedding model**, named after the dated model (for example
   `tracevault_chunks_baai_bge_small_en_v1_5`). Vectors from different models cannot be
   compared, so a model change creates a new collection and the old one keeps serving
   until the switch.
2. **Meaning and keywords in the same collection**: a dense vector and a keyword (BM25)
   vector per chunk, so one query can use both with the access filter applied once.
3. **Our own keyword encoder** (`indexing/sparse.py`). It keeps codes like `SEC-STD-204`
   whole and as parts, has no heavy dependency, and runs identically at ingestion and at
   query time. Qdrant adds the IDF part of BM25 at search time.
4. **The parent document is stored in each child's payload.** The access fields protect
   the parent text exactly as they protect the child, so there is no separate lookup that
   could bypass the rules. Cost: duplicated text, acceptable at this document size.
5. **Two fingerprints per document**: `content_hash` (title, text, chunking settings) and
   `meta_hash` (department, access level, status, version, dates). Changed content is
   re-embedded; changed metadata updates the payload only, so an access change needs no
   embedding call and takes effect immediately.
6. **Order of operations on sync**: access changes and deletions first, then embed, then
   write new chunks, then remove stale ones. Revocations never wait for an embedding call,
   and a document is never briefly missing.
7. **Fail closed in the filter**: `acl_filter` only matches the four valid access levels, so
   a point with a corrupted level is invisible to everyone, admins included.
8. **`PIPELINE_VERSION`** is part of the content hash. Bump it when chunking or keyword
   encoding changes, to force a clean re-index.

## Consequences

- The filter in `policy/qdrant_filter.py` and the rule in `policy/rules.py` are two
  implementations of one policy. A test compares them for every demo user and document.
- Index state is read back from payloads, which is fine for tens of thousands of chunks. A
  larger system would keep a manifest table in Postgres.
- Whole-document parents suit short policy documents. Very long documents would need
  section-level parents.

## Amendment: embedding model (step 1.5)

Mistral's API has no free plan and was dropped entirely, so embeddings use a local model, `BAAI/bge-small-en-v1.5`
(384 dimensions, FastEmbed/ONNX, about 216 MB of memory loaded, 64 MB on disk). Providers
share one interface, so a hosted model can replace it later: a new collection is built and
the old one keeps serving until the switch. Ingestion happens on the laptop; the deployed
server only embeds the user's question. Re-check memory on Linux/Render in Phase 7.

Measured on Linux (2026-12-16): the app with the model loaded, one question embedded and
searched, peaks at about 345 MB. Render's free 512 MB leaves limited headroom.
