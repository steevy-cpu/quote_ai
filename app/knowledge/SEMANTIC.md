# Greenview semantic retrieval experiment

The experimental Python entry point is `app.knowledge.semantic:retrieve`. It accepts the same keyword arguments and returns the same citation fields as the Phase 2A retriever. The experiment uses the six frozen Markdown sections and the original twelve development questions.

## Model and setup

The CPU encoder is `sentence-transformers/all-MiniLM-L6-v2`. The revision used for inference is identified by the SHA-256 of the published ONNX archive, `913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3`. The export's tokenizer configuration references upstream snapshot `7dbbc90392e2f80f3d3c277d6e90027e55de9125`. The loader verifies the exact ONNX and tokenizer file hashes at startup. [Model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) · [Publisher's archive and checksum](https://github.com/chroma-core/chroma/blob/main/chromadb/utils/embedding_functions/onnx_mini_lm_l6_v2.py)

From the repository root, use Python 3.13 (tested with 3.13.5). Direct dependencies are pinned in `requirements-semantic.txt`.

```sh
python3.13 -m venv ~/.venvs/quoteai-semantic
. ~/.venvs/quoteai-semantic/bin/activate
python -m pip install -r app/knowledge/requirements-semantic.txt
```

If the ONNX bundle is already extracted at the location below, the tests and evaluator can use it immediately. Otherwise run this one-time setup in a shell:

```sh
(
  set -eu
  model_store="$HOME/.cache/chroma/onnx_models/all-MiniLM-L6-v2"
  mkdir -p "$model_store"
  cd "$model_store"
  curl --fail --location --retry 2 -o onnx.tar.gz https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz
  echo '913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3  onnx.tar.gz' | shasum -a 256 -c -
  tar -xzf onnx.tar.gz onnx/model.onnx onnx/tokenizer.json
)
```

For a different local installation, set `QUOTEAI_MODEL_DIR` to the directory containing the two extracted files. Searches use only the local tokenizer, ONNX Runtime CPU provider, and NumPy.

## Reproduce the comparison

```sh
python -B -m unittest discover -s tests/knowledge -v
PYTHONPATH=. python -B tests/knowledge/evaluate_dev.py
PYTHONPATH=. python -B tests/knowledge/compare_semantic.py
```

Each encoder input is the section title, one space, and the complete section body, as in Phase 2A. Queries and passages use the same encoder, a 256-token limit, attention-mask mean pooling, and L2 normalization. Each query is compared with every passage by dot product of unit vectors (cosine). Equal scores are ordered by chunk ID. Answers are the original Markdown section bodies.

The ignored `.semantic-cache/` stores passage vectors across runs. Its key covers the ordered encoder inputs, model ID, export revision, encoder settings, and runtime versions. The retriever rereads the sources on each search and builds a fresh cache entry when the key changes.

The comparison prints all six semantic scores before filtering, then reports the predeclared inclusive cutoffs 0.25, 0.35, and 0.45. The middle cutoff was selected for the per-question comparison before running the experiment. TF-IDF retains its Phase 2A cutoff of 0.20. Each supported case counts once per metric. Q8 requires both passages for all@3. Citation counts include each result returned at each limit, including repeated top hits. The evaluator verifies text and source against the original Markdown. All measures are direct Python development results. MCP transport and agent actions are outside these tests.
