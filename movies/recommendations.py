
import re
import math
from collections import Counter

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .semantic_ai import calculate_semantic_similarities


# --------------------------------------------------
# TEXT CLEANING
# --------------------------------------------------

def normalise(value):
    return re.sub(r"\s+", " ", str(value or "").lower()).strip()


def clean_text(value):
    value = normalise(value)
    value = re.sub(r"[^a-z0-9\s]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def safe_number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


# --------------------------------------------------
# MOVIE INFORMATION
# --------------------------------------------------

def get_item_genres(item):
    genres = item.get("genre_names", [])

    if not genres:
        genres = item.get("genres", [])

    if genres and isinstance(genres[0], dict):
        genres = [genre.get("name", "") for genre in genres]

    if not genres:
        genres = item.get("genre_ids", [])

    return {
        normalise(genre)
        for genre in genres
        if normalise(genre)
    }


def get_item_keywords(item):
    keywords = item.get("keyword_names", [])

    if not keywords:
        keywords = item.get("keywords", [])

    if keywords and isinstance(keywords[0], dict):
        keywords = [
            keyword.get("name", "")
            for keyword in keywords
        ]

    return {
        normalise(keyword)
        for keyword in keywords
        if normalise(keyword)
    }


def build_description(item):
    title = item.get("title") or item.get("name") or ""
    overview = item.get("overview", "")

    genres = " ".join(sorted(get_item_genres(item)))
    keywords = " ".join(sorted(get_item_keywords(item)))

    return (
        f"Title: {title}. "
        f"Story: {overview}. "
        f"Themes and genres: {genres}. "
        f"Story concepts and keywords: {keywords}."
    )


# --------------------------------------------------
# TEXT SIMILARITY
# --------------------------------------------------

def calculate_text_similarities(items, favourite_index):
    count = len(items)

    if count < 2:
        return [0.0] * count

    descriptions = [
        build_description(item)
        for item in items
    ]

    word_scores = [0.0] * count
    char_scores = [0.0] * count

    try:
        word_vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            max_features=12000,
            sublinear_tf=True,
        )

        word_matrix = word_vectorizer.fit_transform(descriptions)

        word_scores = cosine_similarity(
            word_matrix[favourite_index:favourite_index + 1],
            word_matrix,
        )[0].tolist()

    except ValueError:
        pass

    try:
        char_vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            max_features=12000,
            sublinear_tf=True,
        )

        char_matrix = char_vectorizer.fit_transform(descriptions)

        char_scores = cosine_similarity(
            char_matrix[favourite_index:favourite_index + 1],
            char_matrix,
        )[0].tolist()

    except ValueError:
        pass

    return [
        (word_scores[index] * 0.75)
        + (char_scores[index] * 0.25)
        for index in range(count)
    ]


# --------------------------------------------------
# KEYWORD SIMILARITY
# --------------------------------------------------

def calculate_keyword_scores(items, favourite_index):
    favourite_keywords = get_item_keywords(
        items[favourite_index]
    )

    scores = []

    for item in items:
        candidate_keywords = get_item_keywords(item)

        if not favourite_keywords or not candidate_keywords:
            scores.append(0.0)
            continue

        intersection = favourite_keywords & candidate_keywords

        union = favourite_keywords | candidate_keywords

        jaccard_score = len(intersection) / max(len(union), 1)

        coverage_score = (
            len(intersection) / max(len(favourite_keywords), 1)
        )

        scores.append(
            (jaccard_score * 0.5)
            + (coverage_score * 0.5)
        )

    return scores


# --------------------------------------------------
# GENRE SIMILARITY
# --------------------------------------------------

def calculate_genre_scores(items, favourite_index, preferred_genres=None):
    favourite_genres = get_item_genres(
        items[favourite_index]
    )

    preferred = {
        normalise(genre)
        for genre in (preferred_genres or [])
        if normalise(genre)
    }

    scores = []

    for item in items:
        candidate_genres = get_item_genres(item)

        if not favourite_genres or not candidate_genres:
            score = 0.0
        else:
            overlap = favourite_genres & candidate_genres

            score = len(overlap) / max(
                len(favourite_genres | candidate_genres),
                1,
            )

        if preferred:
            preferred_overlap = candidate_genres & preferred

            preferred_score = (
                len(preferred_overlap) / len(preferred)
            )

            score = (score * 0.7) + (preferred_score * 0.3)

        scores.append(score)

    return scores


# --------------------------------------------------
# QUALITY AND SOURCE SCORES
# --------------------------------------------------

def calculate_quality_score(item):
    rating = safe_number(item.get("vote_average"))
    votes = safe_number(item.get("vote_count"))

    rating_score = min(max(rating / 10, 0), 1)

    popularity_score = min(
        math.log1p(max(votes, 0)) / math.log1p(10000),
        1,
    )

    return (
        rating_score * 0.75
    ) + (
        popularity_score * 0.25
    )


def calculate_source_score(item):
    score = safe_number(item.get("tmdb_score"))

    return min(max(score, 0), 1)


# --------------------------------------------------
# RECOMMENDATION EXPLANATIONS
# --------------------------------------------------

def explain_recommendation(item, semantic_score, keyword_score, genre_score):
    reasons = []

    if semantic_score >= 0.65:
        reasons.append("Strong story and theme similarity")
    elif semantic_score >= 0.45:
        reasons.append("Related story concepts")

    if keyword_score >= 0.15:
        reasons.append("Shared story keywords")

    if genre_score >= 0.25:
        reasons.append("Matching genres")

    if not reasons:
        reasons.append("Discovered through FlickFind's AI ranking")

    return " • ".join(reasons)


# --------------------------------------------------
# MAIN RECOMMENDATION ENGINE
# --------------------------------------------------

# Weights when the optional local embedding model is ON.
WEIGHTS_WITH_SEMANTIC = {
    "semantic": 0.40, "text": 0.25, "keyword": 0.10,
    "genre": 0.10, "source": 0.08, "quality": 0.07,
}

# Weights when it is OFF (free hosting). Text + keywords carry more weight.
WEIGHTS_NO_SEMANTIC = {
    "semantic": 0.0, "text": 0.45, "keyword": 0.15,
    "genre": 0.12, "source": 0.15, "quality": 0.13,
}


def item_key(item):
    return item.get("id")


def scale_match_percentage(scores):
    """
    Turn raw blended scores into a friendly relative match % (55-99).
    It compares candidates with each other within this one search,
    so the best result is high and weaker ones are lower.
    """
    if not scores:
        return []

    low, high = min(scores), max(scores)

    if high - low < 1e-9:
        return [90] * len(scores)

    return [
        round(55 + 44 * (score - low) / (high - low))
        for score in scores
    ]


def recommend_content(
    items,
    favourite_title,
    preferred_genres=None,
    exclude_ids=None,
    top_n=5,
):
    """
    Rank candidates against one favourite title.

    preferred_genres  -> genre NAMES (e.g. ["Action", "Drama"]), not ids
    exclude_ids       -> set of TMDB ids to hide (e.g. already watched)
    """
    if not items or len(items) < 2:
        return []

    favourite_title_normalised = normalise(favourite_title)
    exclude_ids = set(exclude_ids or [])

    favourite_index = None

    for index, item in enumerate(items):
        title = item.get("title") or item.get("name") or ""

        if normalise(title) == favourite_title_normalised:
            favourite_index = index
            break

    if favourite_index is None:
        return []

    descriptions = [build_description(item) for item in items]

    semantic_scores = calculate_semantic_similarities(
        descriptions[favourite_index],
        descriptions,
    )

    weights = WEIGHTS_WITH_SEMANTIC
    if semantic_scores is None:
        weights = WEIGHTS_NO_SEMANTIC
        semantic_scores = [0.0] * len(items)

    text_scores = calculate_text_similarities(items, favourite_index)
    keyword_scores = calculate_keyword_scores(items, favourite_index)
    genre_scores = calculate_genre_scores(
        items, favourite_index, preferred_genres
    )

    ranked = []

    for index, item in enumerate(items):
        if index == favourite_index or item_key(item) in exclude_ids:
            continue

        semantic = semantic_scores[index]
        text = text_scores[index]
        keyword = keyword_scores[index]
        genre = genre_scores[index]
        source = calculate_source_score(item)
        quality = calculate_quality_score(item)

        final_score = (
            semantic * weights["semantic"]
            + text * weights["text"]
            + keyword * weights["keyword"]
            + genre * weights["genre"]
            + source * weights["source"]
            + quality * weights["quality"]
        )

        result = dict(item)

        result["semantic_score"] = round(semantic, 4)
        result["text_score"] = round(text, 4)
        result["keyword_score"] = round(keyword, 4)
        result["genre_score"] = round(genre, 4)
        result["recommendation_score"] = round(final_score, 4)

        # Without the local model there is no "semantic" score, so describe
        # the match using the text score instead.
        result["recommendation_reason"] = explain_recommendation(
            item,
            semantic if weights["semantic"] else text * 1.6,
            keyword,
            genre,
        )

        ranked.append(result)

    ranked.sort(key=lambda r: r["recommendation_score"], reverse=True)
    ranked = ranked[:top_n]

    percentages = scale_match_percentage(
        [r["recommendation_score"] for r in ranked]
    )
    for result, percent in zip(ranked, percentages):
        result["match_percentage"] = percent

    return ranked


# --------------------------------------------------
# FREE-TEXT QUERY RANKING (used by the Ask AI agent)
# --------------------------------------------------

def rank_for_query(items, query_text, query_keywords=None, query_genres=None,
                   top_n=25):
    """
    Pre-rank candidates for a natural-language request.
    The LLM does the final, smarter re-ranking on this shortlist.
    """
    if not items:
        return []

    query_keywords = {normalise(k) for k in (query_keywords or []) if normalise(k)}
    query_genres = {normalise(g) for g in (query_genres or []) if normalise(g)}

    descriptions = [build_description(item) for item in items]
    text_scores = [0.0] * len(items)

    try:
        vectorizer = TfidfVectorizer(
            stop_words="english", ngram_range=(1, 2), sublinear_tf=True
        )
        matrix = vectorizer.fit_transform([clean_text(query_text)] + descriptions)
        text_scores = cosine_similarity(matrix[0:1], matrix[1:])[0].tolist()
    except ValueError:
        pass

    ranked = []

    for index, item in enumerate(items):
        genres = get_item_genres(item)
        genre_score = (
            len(genres & query_genres) / max(len(query_genres), 1)
            if query_genres else 0.0
        )

        overview_words = set(clean_text(item.get("overview", "")).split())
        keyword_hits = sum(
            1 for k in query_keywords
            if k in overview_words or k in get_item_keywords(item)
        )
        keyword_score = keyword_hits / max(len(query_keywords), 1) if query_keywords else 0.0

        score = (
            text_scores[index] * 0.35
            + keyword_score * 0.15
            + genre_score * 0.15
            + calculate_source_score(item) * 0.20
            + calculate_quality_score(item) * 0.15
        )

        result = dict(item)
        result["prerank_score"] = round(score, 4)
        ranked.append(result)

    ranked.sort(key=lambda r: r["prerank_score"], reverse=True)
    return ranked[:top_n]


# --------------------------------------------------
# PUBLIC FUNCTIONS USED BY VIEWS.PY
# --------------------------------------------------

def recommend_movies(movies, favourite_title, preferred_genres=None,
                     exclude_ids=None, top_n=5):
    return recommend_content(
        movies, favourite_title, preferred_genres, exclude_ids, top_n
    )


def recommend_tv_shows(shows, favourite_title, preferred_genres=None,
                       exclude_ids=None, top_n=5):
    return recommend_content(
        shows, favourite_title, preferred_genres, exclude_ids, top_n
    )
