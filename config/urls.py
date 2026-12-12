from django.contrib import admin
from django.urls import path
from movies import views
from movies import library_views

urlpatterns = [
    path("admin/", admin.site.urls),

    # Homepage
    path("", views.home, name="home"),

    # User accounts
    path("signup/", views.signup_view, name="signup"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("account/", views.account_view, name="account"),

    # Saved library API
    path(
        "api/saved-titles/",
        library_views.saved_titles_api,
        name="saved_titles_api"
    ),

    # Movies and TV
    path(
        "load-more-movies/",
        views.load_more_movies,
        name="load_more_movies"
    ),
    path(
        "search-movies/",
        views.search_movies,
        name="search_movies"
    ),
    path(
        "search-tv-shows/",
        views.search_tv_shows,
        name="search_tv_shows"
    ),

    # AI recommendations
    path(
        "get-recommendations/",
        views.get_recommendations,
        name="get_recommendations"
    ),
    path(
        "get-tv-recommendations/",
        views.get_tv_recommendations,
        name="get_tv_recommendations"
    ),

    # Free-text AI agent ("Ask AI")
    path("ask-ai/", views.ask_ai, name="ask_ai"),

    # Health check (used by the hosting platform)
    path("healthz", views.healthz, name="healthz"),

    # Movie and TV details
    path(
        "movie-details/<int:movie_id>/",
        views.movie_details,
        name="movie_details"
    ),
    path(
        "tv-details/<int:show_id>/",
        views.tv_details,
        name="tv_details"
    ),
]