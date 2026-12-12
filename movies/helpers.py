"""Shared helpers used by views.py and agent.py."""

from concurrent.futures import ThreadPoolExecutor

from django.core.cache import cache
from requests.exceptions import RequestException

from .models import SavedTitle


# --------------------------------------------------
# TMDB RESPONSE HELPERS
# --------------------------------------------------

def extract_results(data):
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        return data.get("results", [])

    return []


def extract_total_pages(data):
    if isinstance(data, dict):
        return data.get("total_pages", 1)

    return 1


def extract_keyword_ids(keywords):
    return [str(k["id"]) for k in keywords if k.get("id")]


def extract_keyword_names(keywords):
    return [k["name"] for k in keywords if k.get("name")]


def collect_candidates(sources):
    """Merge several (items, weight) lists into one de-duplicated list."""
    candidates = {}

    for items, source_weight in sources:
        for index, original_item in enumerate(items):
            candidate_id = original_item.get("id")

            if not candidate_id:
                continue

            position_weight = source_weight * (
                1 - 0.3 * index / max(len(items), 1)
            )

            if candidate_id not in candidates:
                item = dict(original_item)
                item["tmdb_score"] = position_weight
                item["source_count"] = 1
                candidates[candidate_id] = item
            else:
                existing = candidates[candidate_id]
                existing["tmdb_score"] = max(
                    existing.get("tmdb_score", 0), position_weight
                )
                existing["source_count"] += 1

    return list(candidates.values())


def attach_keywords(items, fetch_keywords, limit=40, workers=8):
    """
    Fetch TMDB keywords for the best `limit` items IN PARALLEL.
    (The first version did these one by one, which was very slow.)
    """
    for item in items:
        item["keyword_names"] = []

    ordered = sorted(
        items, key=lambda i: i.get("tmdb_score", 0), reverse=True
    )[:limit]

    def work(item):
        try:
            return item, extract_keyword_names(fetch_keywords(item["id"]))
        except RequestException:
            return item, []

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for item, names in pool.map(work, ordered):
            item["keyword_names"] = names

    return items


def run_parallel(tasks, workers=8):
    """
    tasks = [(callable, weight), ...]
    Runs every callable at once; returns [(results_list, weight), ...].
    A failing TMDB call just returns an empty list.
    """
    def work(task):
        func, weight = task
        try:
            return extract_results(func()), weight
        except RequestException:
            return [], weight

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(work, tasks))


# --------------------------------------------------
# GENRES
# --------------------------------------------------

def genre_names_from_ids(genre_ids, genre_map):
    """
    The website sends genre IDS (checkbox values) but the scoring compares
    genre NAMES. This converts ids -> names. (This was a bug in v1: the
    genre boost never matched.)
    """
    names = []

    for raw in genre_ids or []:
        try:
            name = genre_map.get(int(raw))
        except (TypeError, ValueError):
            name = None

        if name:
            names.append(name)

    return names


# --------------------------------------------------
# USER TASTE (watched / wishlist)
# --------------------------------------------------

def get_user_taste(request, max_titles=12):
    """
    Combines what the browser sent (works for guests) with the saved
    library in the database (logged-in users).

    Returns:
      seen  -> {"movie": {ids}, "tv": {ids}}   titles to hide (already watched)
      likes -> list of title strings            used as taste signal
    """
    seen = {"movie": set(), "tv": set()}
    likes = []

    for value in request.GET.getlist("seen")[:200]:
        media, _, raw_id = value.partition(":")
        if media in seen and raw_id.isdigit():
            seen[media].add(int(raw_id))

    for title in request.GET.getlist("likes")[:max_titles]:
        title = title.strip()[:120]
        if title:
            likes.append(title)

    if request.user.is_authenticated:
        saved = SavedTitle.objects.filter(user=request.user)[:200]

        for entry in saved:
            if entry.list_type == "watched" and entry.media_type in seen:
                seen[entry.media_type].add(entry.tmdb_id)

            if entry.title and entry.title not in likes:
                likes.append(entry.title)

    return seen, likes[:max_titles]


# --------------------------------------------------
# SOFT RATE LIMITS (protect the free LLM quota)
# --------------------------------------------------

def _client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _hit(key, limit, window):
    cache.add(key, 0, window)
    try:
        return cache.incr(key) <= limit
    except ValueError:
        cache.set(key, 1, window)
        return True


def allow_llm(request, per_ip=20, per_hour_total=400):
    """True if this request may spend an LLM call."""
    window = 3600
    return (
        _hit(f"rl:ip:{_client_ip(request)}", per_ip, window)
        and _hit("rl:global", per_hour_total, window)
    )
