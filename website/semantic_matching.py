"""Optional local semantic retrieval for the browsing job seeker.

No remote inference, training, candidate ranking, or persistent skill vectors.
Public-job vectors may be reused in a bounded process-local cache.
The model is downloaded explicitly with python -m website.semantic_matching.
"""
from collections import OrderedDict
from functools import lru_cache
import hashlib
import re
import time
from threading import Lock

import numpy as np
from .job_matching import (
    Match, MAX_JOBS, MAX_SKILLS, MAX_JOB_TEXT, contains_phrase, tokenize,
)

MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MIN_SIMILARITY = 0.30  # Uncalibrated demo threshold, not a qualification threshold.
MAX_CHUNKS = 5
_INFERENCE_LOCK = Lock()
# Process-local cache: at most ~8 MiB of vector payload plus Python overhead.
# Only current public job chunks may populate it; queries are always encoded anew.
JOB_CACHE_ENTRIES = 2048
JOB_CACHE_TTL = 300
JOB_CACHE_VECTOR_BYTES = 4096


class JobEmbeddingCache:
    def __init__(self, limit=JOB_CACHE_ENTRIES, ttl=JOB_CACHE_TTL):
        self.limit, self.ttl = limit, ttl
        self.entries = OrderedDict()
        self.model = None

    def prepare(self, model, now):
        if model is not self.model:
            self.entries.clear()
            self.model = model
        for key, (expires, _) in list(self.entries.items()):
            if expires <= now:
                del self.entries[key]

    def get(self, key):
        pair = self.entries.get(key)
        if pair is None:
            return None
        self.entries.move_to_end(key)
        return pair[1]

    def put(self, key, vector, now):
        if vector.nbytes > JOB_CACHE_VECTOR_BYTES or self.limit <= 0:
            return
        copied = vector.copy()
        copied.setflags(write=False)
        self.entries[key] = (now + self.ttl, copied)
        self.entries.move_to_end(key)
        while len(self.entries) > self.limit:
            self.entries.popitem(last=False)


_JOB_CACHE = JobEmbeddingCache()


class SemanticUnavailable(RuntimeError):
    """Model missing or unable to produce valid embeddings."""


@lru_cache(maxsize=1)
def _local_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(
        MODEL_ID, device="cpu", local_files_only=True,
        trust_remote_code=False, model_kwargs={"use_safetensors": True},
    )


def _job_chunks(job):
    """Bound CPU work: title plus up to four chunks of <= 60 words."""
    title = str(job.get("jobtitle") or "").strip()[:300]
    description = str(job.get("jobdescription") or "")[:MAX_JOB_TEXT]
    chunks = [title] if title else []
    # Preserve phrases near punctuation/newlines while bounding long inputs.
    for sentence in re.split(r"(?<=[.!?؟])\s+|[\n;؛]+", description):
        words = sentence.split()
        for start in range(0, len(words), 60):
            chunk = " ".join(words[start:start + 60])
            if chunk:
                chunks.append(chunk)
            if len(chunks) >= MAX_CHUNKS:
                return chunks
    return chunks


def _normalized_embeddings(model, texts):
    embeddings = np.asarray(model.encode(
        texts, batch_size=16, normalize_embeddings=True,
        convert_to_numpy=True, show_progress_bar=False,
    ), dtype=float)
    if (embeddings.ndim != 2 or embeddings.shape[0] != len(texts)
            or embeddings.shape[1] == 0 or not np.isfinite(embeddings).all()):
        raise ValueError("Invalid embedding matrix")
    norms = np.linalg.norm(embeddings, axis=1)
    if np.any(norms == 0) or not np.isfinite(norms).all():
        raise ValueError("Invalid embedding norms")
    return embeddings / norms[:, None]


def _public_job_units(model, skills, chunks):
    """Caller holds the inference lock. Never persist or cache a skills vector."""
    now = time.monotonic()
    _JOB_CACHE.prepare(model, now)
    keys = [hashlib.sha256(text.encode("utf-8")).digest() for text in chunks]
    resolved, missing = {}, {}
    for key, text in zip(keys, chunks):
        if key in resolved or key in missing:
            continue
        unit = _JOB_CACHE.get(key)
        if unit is None:
            missing[key] = text
        else:
            resolved[key] = unit
    # The first batch still encodes the profile and missing job chunks together.
    # Subsequent batches always encode the profile but only new/changed chunks.
    unit = _normalized_embeddings(model, list(skills) + list(missing.values()))
    query = unit[:len(skills)]
    for key, vector in zip(missing, unit[len(skills):]):
        resolved[key] = vector
        _JOB_CACHE.put(key, vector, now)
    try:
        jobs = np.stack([resolved[key] for key in keys])
        if jobs.shape[1] != query.shape[1]:
            raise ValueError("Embedding dimensions changed")
    except ValueError:
        _JOB_CACHE.entries.clear()
        raise
    return query, jobs


def warm_semantic_model():
    """Initialize local model with fictional strings only; no network or DB."""
    try:
        with _INFERENCE_LOCK:
            model = _local_model()
            return _normalized_embeddings(model, ["data analysis", "تحليل البيانات"]).shape[1]
    except Exception as exc:
        raise SemanticUnavailable("Local semantic model unavailable") from exc


def report_semantic_warmup():
    start = time.perf_counter()
    print("Semantic model warm-up: starting (local cache only)", flush=True)
    try:
        dimensions = warm_semantic_model()
    except SemanticUnavailable:
        print("Semantic model warm-up: REVIEW (unavailable; keyword fallback retained)", flush=True)
        return False
    print(f"Semantic model warm-up: OK ({dimensions} dimensions, "
          f"{time.perf_counter() - start:.2f}s)", flush=True)
    return True


def rank_semantically(skills, jobs, limit=12, *, encoder=None, cache_jobs=False):
    """Rank by average best per-skill cosine, plus explicit phrase coverage.

    Only callers supplying currently visible public listings opt into in-memory
    job vector reuse. Injected encoders always bypass the shared cache.
    """
    skills, jobs = list(skills)[:MAX_SKILLS], list(jobs)[:MAX_JOBS]
    if not skills or not jobs or limit <= 0:
        return []
    chunks = []
    spans = []
    for job in jobs:
        start = len(chunks)
        chunks.extend(_job_chunks(job))
        spans.append((start, len(chunks)))
    if not chunks:
        return []

    try:
        with _INFERENCE_LOCK:
            model = encoder if encoder is not None else _local_model()
            if cache_jobs and encoder is None:
                query, job_units = _public_job_units(model, skills, chunks)
            else:
                unit = _normalized_embeddings(model, skills + chunks)
                query, job_units = unit[:len(skills)], unit[len(skills):]
        similarities = np.clip(query @ job_units.T, 0.0, 1.0)
    except Exception as exc:
        raise SemanticUnavailable("Local semantic model unavailable") from exc

    phrases = [tokenize(skill) for skill in skills]
    ranked = []
    for index, (job, (start, end)) in enumerate(zip(jobs, spans)):
        if start == end:
            continue
        semantic = float(similarities[:, start:end].max(axis=1).mean())
        full_text = (str(job.get("jobtitle") or "") + " " +
                     str(job.get("jobdescription") or ""))[:MAX_JOB_TEXT]
        tokens = tokenize(full_text)
        matched = tuple(s for s, p in zip(skills, phrases) if contains_phrase(tokens, p))
        missing = tuple(s for s, p in zip(skills, phrases) if not contains_phrase(tokens, p))
        if semantic < MIN_SIMILARITY and not matched:
            continue
        score = round(100 * (0.70 * semantic + 0.30 * len(matched) / len(skills)))
        if score:
            ranked.append((score, len(matched), -index, Match(job, min(100, score), matched, missing)))
    ranked.sort(key=lambda entry: entry[:3], reverse=True)
    return [entry[3] for entry in ranked[:limit]]


def prepare_model():
    # Explicit setup downloads public model files only, never user/job text.
    from sentence_transformers import SentenceTransformer

    SentenceTransformer(
        MODEL_ID, device="cpu", trust_remote_code=False,
        model_kwargs={"use_safetensors": True},
    )
    model = _local_model()
    vectors = model.encode(["data analysis", "تحليل البيانات"], normalize_embeddings=True)
    print(f"Semantic model ready: {vectors.shape[1]}-dimensional embeddings (local inference)")


if __name__ == "__main__":
    prepare_model()
