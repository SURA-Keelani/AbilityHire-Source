"""Job-seeker-controlled text matching. No candidate evaluation or personal data.

The model fits TF-IDF on the supplied open job descriptions and the skills query.
It ranks jobs for the person browsing, not people for employers.
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Re-export the shared helpers so existing callers retain their API.
from .skill_text import (
    MAX_SKILLS, MAX_INPUT_LENGTH, MAX_JOB_TEXT, MAX_JOBS, normalize_text,
    tokenize, parse_skills, contains_phrase,
)


@dataclass(frozen=True)
class Match:
    job: Mapping
    score: int
    matched_skills: tuple[str, ...]
    not_mentioned: tuple[str, ...]


def rank_jobs(skills: Iterable[str], jobs: Iterable[Mapping], limit: int = 12) -> list[Match]:
    """Return up to 12 relevant jobs; 0–100 is a heuristic text relevance index.

    65% TF-IDF cosine similarity + 35% fraction of entered skills explicitly
    mentioned. Neither a hiring probability nor a measure of qualification.
    """
    skills = list(skills)[:MAX_SKILLS]
    jobs = list(jobs)[:MAX_JOBS]
    if not skills or not jobs or limit <= 0:
        return []
    skill_tokens = [tokenize(skill) for skill in skills]
    profile = " ".join(token for tokens in skill_tokens for token in tokens)
    if not profile:
        return []
    job_texts = [
        (str(job.get("jobtitle") or "") + " " +
         str(job.get("jobdescription") or ""))[:MAX_JOB_TEXT]
        for job in jobs
    ]
    # Word unigrams and bigrams; tokenize both sides with the same rules.
    vectorizer = TfidfVectorizer(
        tokenizer=tokenize, token_pattern=None, lowercase=False,
        ngram_range=(1, 2), sublinear_tf=True,
    )
    matrix = vectorizer.fit_transform([profile, *job_texts])
    similarities = cosine_similarity(matrix[0:1], matrix[1:]).ravel()
    ranked = []
    for index, (job, description, similarity) in enumerate(zip(jobs, job_texts, similarities)):
        tokens = tokenize(description)
        matched = tuple(skill for skill, phrase in zip(skills, skill_tokens) if contains_phrase(tokens, phrase))
        not_mentioned = tuple(skill for skill, phrase in zip(skills, skill_tokens) if not contains_phrase(tokens, phrase))
        score = round(100 * (0.65 * float(similarity) + 0.35 * len(matched) / len(skills)))
        if score > 0:
            ranked.append((score, len(matched), -index, Match(job, min(100, score), matched, not_mentioned)))
    ranked.sort(key=lambda item: item[:3], reverse=True)
    return [item[3] for item in ranked[:limit]]
