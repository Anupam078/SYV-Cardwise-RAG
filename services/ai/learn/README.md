# learn/ — teaching scripts (do not refactor)

Standalone scripts that show how each RAG piece works. They need the `ollama` Python package and a running Ollama with `nomic-embed-text` plus a chat model.
Production code under `src/cardwise_ai/` is based on `03_in_memory_rag.py` (chunker, retrieval, prompt) and the cases in `03b_rag_eval.py`.

| Script | Shows |
|---|---|
| `01_hello_ollama.py` | an LLM call, cold-load vs generation speed, failure when Ollama is off |
| `02_embeddings_and_cosine.py` | embeddings, cosine similarity, embedding prefixes |
| `03_in_memory_rag.py` | full RAG without a DB: chunk, embed, retrieve with cutoffs, grounded answer |
| `03b_rag_eval.py` | mini evaluation: known-answer, swap-bug, injection and refusal cases |

Findings from running them (also in `docs/05` section 9 and `IMPLEMENTATION.md` D-004 to D-007): phi3 ~21 tok/s vs llama3.1 8B ~7.7 tok/s on the dev laptop; real queries scored 0.60-0.73, off-topic ~0.50, in-domain noise 0.66-0.8; phi3 swapped lounge visits between two cards (2 vs 16) on a "which card" question.
