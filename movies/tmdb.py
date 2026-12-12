"""
TMDB API client for FlickFind.

Improvements over the first version:
  * responses are cached (so repeated searches are instant and use fewer API calls)
  * one shared HTTP session with connection pooling
  * discover helpers accept extra filters (language, year range, AND-genres)
"""

import hashlib
import json

import requests
from requests.adapters import HTTPAdapter
from django.conf import settings
from django.core.cache import cache

TMDB_BASE_URL = "https://api.themoviedb.org/3"
CACHE_SECONDS = 60 * 60 * 6  # 6 hours

_session = requests.Session()
_session.mount("https://", HTTPAdapter(pool_connections=4, pool_maxsize=16))


# CORE API REQUEST

def make_request(endpoint, params=None, cache_seconds=CACHE_SECONDS):
    params = params or {}
    url = f"{TMDB_BASE_URL}/{endpoint.lstrip('/')}"

    cache_key = None
    if cache_seconds:
        raw = json.dumps([endpoint, params], sort_keys=True, default=str)
        cache_key = "tmdb:" + hashlib.md5(raw.encode()).hexdigest()
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    headers = {
        "Authorization": f"Bearer {settings.TMDB_API_TOKEN}",
        "accept": "application/json",
    }

    response = _session.get(url, headers=headers, params=params, timeout=12)
    response.raise_for_status()
    data = response.json()

    if cache_key:
        cache.set(cache_key, data, cache_seconds)

    return data


# MOVIES

def get_popular_movies(page=1):
    data = make_request("movie/popular", {"page": page})
    return data.get("results", [])


def search_movie(title):
    data = make_request("search/movie", {"query": title})
    return data.get("results", [])


def get_movie_recommendations(movie_id, page=1):
    data = make_request(f"movie/{movie_id}/recommendations", {"page": page})
    return data.get("results", [])


def get_similar_movies(movie_id, page=1):
    data = make_request(f"movie/{movie_id}/similar", {"page": page})
    return data.get("results", [])


def get_movie_keywords(movie_id):
    data = make_request(f"movie/{movie_id}/keywords")
    return data.get("keywords", [])


def search_keyword(query):
    """Find TMDB keyword ids for a plain-English keyword."""
    data = make_request("search/keyword", {"query": query})
    return data.get("results", [])


# DISCOVERY (movies + TV share the same filters)

def _discover(
    media,
    genre_ids=None,
    page=1,
    keyword_ids=None,
    sort_by="vote_average.desc",
    vote_count_min=50,
    vote_average_min=6.0,
    genre_and=False,
    language=None,
    year_from=None,
    year_to=None,
):
    params = {
        "page": page,
        "sort_by": sort_by,
        "vote_count.gte": vote_count_min,
        "vote_average.gte": vote_average_min,
        "include_adult": "false",
        "language": "en-US",
    }

    if genre_ids:
        joiner = "," if genre_and else "|"   # "," = must match ALL, "|" = ANY
        params["with_genres"] = joiner.join(str(v) for v in genre_ids)

    if keyword_ids:
        params["with_keywords"] = "|".join(str(v) for v in keyword_ids)

    if language:
        params["with_original_language"] = language

    date_field = "primary_release_date" if media == "movie" else "first_air_date"
    if year_from:
        params[f"{date_field}.gte"] = f"{int(year_from)}-01-01"
    if year_to:
        params[f"{date_field}.lte"] = f"{int(year_to)}-12-31"

    data = make_request(f"discover/{media}", params)
    return data.get("results", [])


def discover_movies(
    genre_ids=None,
    page=1,
    keyword_ids=None,
    sort_by="vote_average.desc",
    vote_count_min=50,
    vote_average_min=6.0,
    **extra,
):
    return _discover(
        "movie", genre_ids, page, keyword_ids,
        sort_by, vote_count_min, vote_average_min, **extra,
    )


def get_movie_genres():
    data = make_request("genre/movie/list", cache_seconds=60 * 60 * 24)
    return {genre["id"]: genre["name"] for genre in data.get("genres", [])}


def get_movie_details(movie_id):
    return make_request(
        f"movie/{movie_id}",
        {"append_to_response": "credits,videos,watch/providers"},
    )


def add_genre_names(movies):
    if not movies:
        return movies

    genres = get_movie_genres()

    for movie in movies:
        movie["genre_names"] = [
            genres[genre_id]
            for genre_id in movie.get("genre_ids", [])
            if genre_id in genres
        ]

    return movies


# TV SHOWS

def get_popular_tv_shows(page=1):
    data = make_request("tv/popular", {"page": page})
    return data.get("results", [])


def search_tv_show(title):
    data = make_request("search/tv", {"query": title})
    return data.get("results", [])


def get_tv_recommendations(show_id, page=1):
    data = make_request(f"tv/{show_id}/recommendations", {"page": page})
    return data.get("results", [])


def get_similar_tv_shows(show_id, page=1):
    data = make_request(f"tv/{show_id}/similar", {"page": page})
    return data.get("results", [])


def get_tv_keywords(show_id):
    data = make_request(f"tv/{show_id}/keywords")
    return data.get("results", [])


def discover_tv_shows(
    genre_ids=None,
    page=1,
    keyword_ids=None,
    sort_by="vote_average.desc",
    vote_count_min=30,
    vote_average_min=6.0,
    **extra,
):
    return _discover(
        "tv", genre_ids, page, keyword_ids,
        sort_by, vote_count_min, vote_average_min, **extra,
    )


def get_tv_genres():
    data = make_request("genre/tv/list", cache_seconds=60 * 60 * 24)
    return {genre["id"]: genre["name"] for genre in data.get("genres", [])}


def get_tv_details(show_id):
    return make_request(
        f"tv/{show_id}",
        {"append_to_response": "credits,videos,watch/providers"},
    )


def add_tv_genre_names(shows):
    if not shows:
        return shows

    genres = get_tv_genres()

    for show in shows:
        show["genre_names"] = [
            genres[genre_id]
            for genre_id in show.get("genre_ids", [])
            if genre_id in genres
        ]

    return shows
