Embedding migration is done through the admin API (no silent changes):
1. `POST /api/v1/embeddings/migrate?provider=gemini&model=<model>`  -> builds a NEW space in the background
2. `GET  /api/v1/embeddings/spaces` -> watch embedded/failed counters (retrieval keeps using the old space)
3. `POST /api/v1/embeddings/spaces/{id}/activate` -> only succeeds when every chunk is embedded with 0 failures
Dimension must equal EMBEDDING_DIM (384). Gemini vectors are requested at that size via outputDimensionality.
