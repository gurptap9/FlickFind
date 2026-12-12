
import logging

from django.shortcuts import render, redirect
from django.http import JsonResponse, HttpResponse
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.views.decorators.http import require_POST, require_GET

from requests.exceptions import RequestException

from .forms import SignUpForm
from .models import SavedTitle

from .tmdb import (
    get_popular_movies,
    add_genre_names,
    search_movie,
    get_movie_recommendations as tmdb_movie_recommendations,
    get_similar_movies,
    discover_movies,
    get_popular_tv_shows,
    add_tv_genre_names,
    search_tv_show,
    get_tv_recommendations as tmdb_tv_recommendations,
    get_similar_tv_shows,
    discover_tv_shows,
    get_movie_genres,
    get_tv_genres,
    get_movie_details,
    get_tv_details,
    get_movie_keywords,
    get_tv_keywords,
)

from .recommendations import (
    recommend_movies,
    recommend_tv_shows,
    normalise,
)

from .helpers import (
    extract_results,
    extract_total_pages,
    extract_keyword_ids,
    extract_keyword_names,
    collect_candidates,
    attach_keywords,
    run_parallel,
    genre_names_from_ids,
    get_user_taste,
    allow_llm,
)

from .agent import run_agent, explain_with_llm

logger = logging.getLogger(__name__)


def pick_best_match(results, title, name_key):
    """
    Search results are sorted by TMDB relevance, but the first hit is not
    always the one the user means. Prefer an exact title match, and among
    exact matches the most-voted one.
    """
    if not results:
        return None

    wanted = normalise(title)
    top = results[:8]

    exact = [r for r in top if normalise(r.get(name_key, "")) == wanted]

    if exact:
        return max(exact, key=lambda r: r.get("vote_count", 0))

    return top[0]


# --------------------------------------------------
# HOME
# --------------------------------------------------

def home(request):
    try:
        movies = extract_results(get_popular_movies(page=1))
        shows = extract_results(get_popular_tv_shows(page=1))
        movie_genres = get_movie_genres()
        tv_genres = get_tv_genres()
    except RequestException:
        logger.exception("TMDB unavailable while loading the homepage")
        movies, shows, movie_genres, tv_genres = [], [], {}, {}

    return render(request, "movies/home.html", {
        "movies": movies,
        "shows": shows,
        "movie_genres": movie_genres,
        "tv_genres": tv_genres,
    })


# --------------------------------------------------
# USER ACCOUNTS
# --------------------------------------------------

def signup_view(request):
    if request.user.is_authenticated:
        return redirect("account")

    if request.method == "POST":
        form = SignUpForm(request.POST)

        if form.is_valid():
            user = form.save()
            login(request, user)

            messages.success(
                request,
                "Your FlickFind account has been created!"
            )

            return redirect("account")
    else:
        form = SignUpForm()

    return render(request, "movies/signup.html", {
        "form": form
    })


def login_view(request):
    if request.user.is_authenticated:
        return redirect("account")

    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)

        if form.is_valid():
            user = form.get_user()
            login(request, user)

            messages.success(
                request,
                "Welcome back to FlickFind!"
            )

            return redirect("account")
    else:
        form = AuthenticationForm()

    return render(request, "movies/login.html", {
        "form": form
    })


@login_required
def account_view(request):
    saved_titles = SavedTitle.objects.filter(user=request.user)

    return render(request, "movies/account.html", {
        "wishlist": saved_titles.filter(list_type="wishlist"),
        "watched": saved_titles.filter(list_type="watched"),
    })


@login_required
@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You have been logged out.")

    return redirect("home")


# --------------------------------------------------
# LOAD MORE MOVIES
# --------------------------------------------------

def load_more_movies(request):
    try:
        page = max(2, int(request.GET.get("page", 2)))
    except (ValueError, TypeError):
        page = 2

    try:
        data = get_popular_movies(page=page)
    except RequestException:
        return JsonResponse({"movies": [], "has_more": False}, status=502)

    movies = extract_results(data)

    return JsonResponse({
        "movies": movies,
        "has_more": page < extract_total_pages(data),
    })


# --------------------------------------------------
# SEARCH
# --------------------------------------------------

def search_movies(request):
    query = request.GET.get("q", "").strip()

    if not query:
        return JsonResponse({"movies": []})

    try:
        return JsonResponse({"movies": search_movie(query)})
    except RequestException:
        return JsonResponse({"movies": [], "error": "Search is unavailable right now."}, status=502)


def search_tv_shows(request):
    query = request.GET.get("q", "").strip()

    if not query:
        return JsonResponse({"shows": []})

    try:
        return JsonResponse({"shows": search_tv_show(query)})
    except RequestException:
        return JsonResponse({"shows": [], "error": "Search is unavailable right now."}, status=502)


# --------------------------------------------------
# MOVIE DETAILS
# --------------------------------------------------

def movie_details(request, movie_id):
    try:
        details = get_movie_details(movie_id)

        providers = (
            details.get("watch/providers", {})
            .get("results", {})
            .get("IN", {})
        )

        details["watch_region"] = "IN"
        details["watch_providers"] = providers

        return JsonResponse(details)

    except RequestException:
        return JsonResponse(
            {"error": "Could not load movie details. Please try again."},
            status=502
        )


# --------------------------------------------------
# TV DETAILS
# --------------------------------------------------

def tv_details(request, show_id):
    try:
        details = get_tv_details(show_id)

        providers = (
            details.get("watch/providers", {})
            .get("results", {})
            .get("IN", {})
        )

        details["watch_region"] = "IN"
        details["watch_providers"] = providers

        return JsonResponse(details)

    except RequestException:
        return JsonResponse(
            {"error": "Could not load TV details. Please try again."},
            status=502
        )


# --------------------------------------------------
# MOVIE CANDIDATES
# --------------------------------------------------

def get_movie_candidates(movie_id, preferred_genres, keyword_ids=None):
    tasks = [
        (lambda: tmdb_movie_recommendations(movie_id, page=1), 0.95),
        (lambda: get_similar_movies(movie_id, page=1), 0.85),
    ]

    if preferred_genres:
        tasks.append((lambda: discover_movies(
            genre_ids=preferred_genres, page=1), 0.50))

    if keyword_ids:
        tasks.append((lambda: discover_movies(
            keyword_ids=keyword_ids[:5], page=1,
            vote_count_min=10, vote_average_min=5.0), 0.90))

    # (v1 also mixed in "popular movies" here; they were mostly noise.)

    movies = collect_candidates(run_parallel(tasks))
    movies = add_genre_names(movies)

    return attach_keywords(movies, get_movie_keywords, limit=30)


# --------------------------------------------------
# TV CANDIDATES
# --------------------------------------------------

def get_tv_candidates(show_id, preferred_genres, keyword_ids=None):
    tasks = [
        (lambda: tmdb_tv_recommendations(show_id, page=1), 0.95),
        (lambda: get_similar_tv_shows(show_id, page=1), 0.85),
    ]

    if preferred_genres:
        tasks.append((lambda: discover_tv_shows(
            genre_ids=preferred_genres, page=1), 0.50))

    if keyword_ids:
        tasks.append((lambda: discover_tv_shows(
            keyword_ids=keyword_ids[:5], page=1,
            vote_count_min=10, vote_average_min=5.0), 0.90))

    shows = collect_candidates(run_parallel(tasks))
    shows = add_tv_genre_names(shows)

    return attach_keywords(shows, get_tv_keywords, limit=30)


# --------------------------------------------------
# MOVIE RECOMMENDATIONS
# --------------------------------------------------

@require_GET
def get_recommendations(request):
    favourite_title = request.GET.get("title", "").strip()[:200]
    preferred_ids = request.GET.getlist("genres")

    if not favourite_title:
        return JsonResponse({"error": "Please enter a movie title."}, status=400)

    try:
        favourite_movie = pick_best_match(
            search_movie(favourite_title), favourite_title, "title"
        )

        if not favourite_movie:
            return JsonResponse({"error": "Movie not found."}, status=404)

        favourite_movie = add_genre_names([favourite_movie])[0]

        favourite_keywords = get_movie_keywords(favourite_movie["id"])
        favourite_movie["keyword_names"] = extract_keyword_names(favourite_keywords)
        keyword_ids = extract_keyword_ids(favourite_keywords)

        movies = get_movie_candidates(favourite_movie["id"], preferred_ids, keyword_ids)

        favourite_movie["tmdb_score"] = 1.0

        movies = [m for m in movies if m["id"] != favourite_movie["id"]]
        movies.append(favourite_movie)

        seen, likes = get_user_taste(request)

        recommendations = recommend_movies(
            movies,
            favourite_movie["title"],
            genre_names_from_ids(preferred_ids, get_movie_genres()),
            exclude_ids=seen["movie"],
        )

        if allow_llm(request):
            recommendations = explain_with_llm(
                favourite_movie["title"], recommendations, likes
            )

        return JsonResponse({
            "favourite": favourite_movie["title"],
            "recommendations": recommendations,
            "candidates_checked": len(movies),
            "keywords_used": favourite_movie["keyword_names"],
        })

    except RequestException:
        return JsonResponse(
            {"error": "Could not contact TMDB. Please try again in a moment."},
            status=502,
        )


# --------------------------------------------------
# TV RECOMMENDATIONS
# --------------------------------------------------

@require_GET
def get_tv_recommendations(request):
    favourite_title = request.GET.get("title", "").strip()[:200]
    preferred_ids = request.GET.getlist("genres")

    if not favourite_title:
        return JsonResponse({"error": "Please enter a TV show title."}, status=400)

    try:
        favourite_show = pick_best_match(
            search_tv_show(favourite_title), favourite_title, "name"
        )

        if not favourite_show:
            return JsonResponse({"error": "TV show not found."}, status=404)

        favourite_show = add_tv_genre_names([favourite_show])[0]

        favourite_keywords = get_tv_keywords(favourite_show["id"])
        favourite_show["keyword_names"] = extract_keyword_names(favourite_keywords)
        keyword_ids = extract_keyword_ids(favourite_keywords)

        shows = get_tv_candidates(favourite_show["id"], preferred_ids, keyword_ids)

        favourite_show["tmdb_score"] = 1.0

        shows = [s for s in shows if s["id"] != favourite_show["id"]]
        shows.append(favourite_show)

        seen, likes = get_user_taste(request)

        recommendations = recommend_tv_shows(
            shows,
            favourite_show["name"],
            genre_names_from_ids(preferred_ids, get_tv_genres()),
            exclude_ids=seen["tv"],
        )

        if allow_llm(request):
            recommendations = explain_with_llm(
                favourite_show["name"], recommendations, likes
            )

        return JsonResponse({
            "favourite": favourite_show["name"],
            "recommendations": recommendations,
            "candidates_checked": len(shows),
            "keywords_used": favourite_show["keyword_names"],
        })

    except RequestException:
        return JsonResponse(
            {"error": "Could not contact TMDB. Please try again in a moment."},
            status=502,
        )


# --------------------------------------------------
# ASK AI (free-text agent)
# --------------------------------------------------

@require_GET
def ask_ai(request):
    query = request.GET.get("q", "").strip()
    media_pref = request.GET.get("media", "any")

    if not query:
        return JsonResponse(
            {"error": "Tell me what you feel like watching."}, status=400
        )

    seen, likes = get_user_taste(request)

    try:
        result = run_agent(
            query,
            media_pref,
            seen,
            likes,
            use_llm=allow_llm(request),
        )
    except RequestException:
        return JsonResponse(
            {"error": "Could not contact TMDB. Please try again in a moment."},
            status=502,
        )

    if result.get("error"):
        return JsonResponse(result, status=400)

    return JsonResponse(result)


def healthz(request):
    return HttpResponse("ok")
