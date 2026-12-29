"""Local Chroma retrieval for public job text, followed by skill-aware reranking.

MySQL remains authoritative. Each search refreshes its bounded eligible snapshot.
Query vectors are used only in memory; only job chunk vectors and hashed IDs are stored.
"""
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from threading import Lock

import numpy as np
from .job_matching import Match, MAX_JOBS, MAX_SKILLS, MAX_JOB_TEXT, contains_phrase, tokenize
from .semantic_matching import MODEL_ID, MIN_SIMILARITY, _local_model, _job_chunks, _INFERENCE_LOCK

INDEX_PATH = Path.home() / ".abilityhire" / "vectors-v1"
NEIGHBORS = 50
_INDEX_LOCK = Lock()


class VectorUnavailable(RuntimeError):
    """The local index or model could not be used."""


@dataclass(frozen=True)
class VectorStats:
    indexed_chunks: int
    new_chunks: int
    candidate_jobs: int


@lru_cache(maxsize=1)
def _client():
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(
        path=str(INDEX_PATH),
        settings=Settings(anonymized_telemetry=False),
    )


def _collection(source):
    if source not in ("demo", "live"):
        raise ValueError("Invalid source")
    return _client().get_or_create_collection(
        name=f"abilityhire-{source}-minilm-v1",
        embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
    )


def _unit_matrix(values, count):
    matrix = np.asarray(values, dtype=float)
    if (matrix.ndim != 2 or matrix.shape[0] != count or matrix.shape[1] == 0
            or not np.isfinite(matrix).all()):
        raise ValueError("Invalid vectors")
    norms = np.linalg.norm(matrix, axis=1)
    if np.any(norms == 0):
        raise ValueError("Zero-length vector")
    return matrix / norms[:, None]


def _encode(model, texts):
    with _INFERENCE_LOCK:
        vectors = model.encode(texts, batch_size=16, normalize_embeddings=True,
                               convert_to_numpy=True, show_progress_bar=False)
    return _unit_matrix(vectors, len(texts))


def _records(jobs):
    # Including the chunk content makes changed job descriptions invalidate old vectors.
    records = {}
    for index, job in enumerate(jobs):
        for position, chunk in enumerate(_job_chunks(job)):
            key = json.dumps([MODEL_ID, str(job["jobID"]), position, chunk], ensure_ascii=False)
            vector_id = hashlib.sha256(key.encode("utf-8")).hexdigest()
            records[vector_id] = (index, chunk)
    return records


def _rank(skills, jobs, source, collection, encoder):
    records = _records(jobs)
    ids = set(records)
    existing = set(collection.get(include=[])["ids"])
    stale = sorted(existing - ids)
    missing = sorted(ids - existing)
    # Only delete entries from this search collection, never MySQL records.
    if stale:
        collection.delete(ids=stale)
    if not records:
        return [], VectorStats(0, 0, 0)
    model = encoder if encoder is not None else _local_model()
    if missing:
        vectors = _encode(model, [records[key][1] for key in missing])
        collection.upsert(ids=missing, embeddings=vectors.tolist())

    # The user skill vectors are not inserted into Chroma.
    query = _encode(model, skills)
    neighbors = collection.query(query_embeddings=query.tolist(),
                                 n_results=min(NEIGHBORS, len(records)), include=["distances"])
    if len(neighbors["ids"]) != len(skills):
        raise ValueError("Unexpected retrieval response")
    candidates = {records[vector_id][0] for group in neighbors["ids"]
                  for vector_id in group if vector_id in records}

    # Add literal skill matches even when not among nearest chunk neighbors.
    phrases = [tokenize(skill) for skill in skills]
    evidence = {}
    for index, job in enumerate(jobs):
        full_text = (str(job.get("jobtitle") or "") + " " +
                     str(job.get("jobdescription") or ""))[:MAX_JOB_TEXT]
        tokens = tokenize(full_text)
        matched = tuple(s for s, p in zip(skills, phrases) if contains_phrase(tokens, p))
        not_mentioned = tuple(s for s, p in zip(skills, phrases) if not contains_phrase(tokens, p))
        evidence[index] = (matched, not_mentioned)
        if matched:
            candidates.add(index)
    # Read all stored chunks for retrieved jobs and rerank using the previous formula.
    selected = [key for key, (index, _) in records.items() if index in candidates]
    if not selected:
        return [], VectorStats(len(records), len(missing), 0)
    stored = collection.get(ids=selected, include=["embeddings"])
    if set(stored["ids"]) != set(selected):
        raise ValueError("Index changed before reranking")
    matrix = _unit_matrix(stored["embeddings"], len(selected))
    similarities = np.clip(query @ matrix.T, 0., 1.)
    grouped = {}
    for column, key in enumerate(stored["ids"]):
        grouped.setdefault(records[key][0], []).append(column)
    ranked = []
    for index, columns in grouped.items():
        semantic = float(similarities[:, columns].max(axis=1).mean())
        matched, not_mentioned = evidence[index]
        if semantic < MIN_SIMILARITY and not matched:
            continue
        score = round(100 * (0.70 * semantic + 0.30 * len(matched) / len(skills)))
        if score:
            ranked.append((score, len(matched), -index,
                           Match(jobs[index], min(100, score), matched, not_mentioned)))
    ranked.sort(key=lambda item: item[:3], reverse=True)
    return [item[3] for item in ranked[:12]], VectorStats(len(records), len(missing), len(grouped))


def rank_with_vectors(skills, jobs, source="live", *, collection=None, encoder=None):
    skills, jobs = list(skills)[:MAX_SKILLS], list(jobs)[:MAX_JOBS]
    if not skills:
        return [], VectorStats(0, 0, 0)
    try:
        # A single process handles index synchronization serially.
        with _INDEX_LOCK:
            target = collection if collection is not None else _collection(source)
            return _rank(skills, jobs, source, target, encoder)
    except Exception as exc:
        raise VectorUnavailable("Local vector retrieval unavailable") from exc


if __name__ == "__main__":
    from .matching_demo import DEMO_JOBS
    results, stats = rank_with_vectors(["Neural Networks", "Image Recognition"], DEMO_JOBS, "demo")
    print(f"Chroma ready: {stats.indexed_chunks} indexed chunks, {stats.new_chunks} new, "
          f"{stats.candidate_jobs} candidate jobs, {len(results)} results")
