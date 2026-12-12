"""
Offline tests: TMDB and the LLM are faked, so no internet or API keys needed.
Run with:  python manage.py test
"""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from movies.helpers import genre_names_from_ids
from movies.models import SavedTitle

MOVIE_GENRES = [{"id": 28, "name": "Action"}, {"id": 35, "name": "Comedy"},
                {"id": 878, "name": "Science Fiction"}, {"id": 18, "name": "Drama"}]
TV_GENRES = [{"id": 10759, "name": "Action & Adventure"}, {"id": 35, "name": "Comedy"},
             {"id": 10765, "name": "Sci-Fi & Fantasy"}, {"id": 18, "name": "Drama"}]


def make_item(i, media="movie", genres=(878,), overview=None, lang="en"):
    key = "title" if media == "movie" else "name"
    date_key = "release_date" if media == "movie" else "first_air_date"
    return {
        "id": i, key: f"{media.title()} {i}", date_key: "2015-05-01",
        "overview": overview or f"A story about time travel and a scientist number {i}.",
        "genre_ids": list(genres), "vote_average": 7.0 + (i % 3) * 0.5,
        "vote_count": 500 + i, "poster_path": f"/p{i}.jpg", "original_language": lang,
    }


MOVIES = [make_item(i) for i in range(1, 31)]
SHOWS = [make_item(100 + i, "tv", genres=(10765,)) for i in range(1, 21)]


def fake_request(endpoint, params=None, cache_seconds=None):
    params = params or {}
    if endpoint == "genre/movie/list":
        return {"genres": MOVIE_GENRES}
    if endpoint == "genre/tv/list":
        return {"genres": TV_GENRES}
    if endpoint == "search/movie":
        q = params["query"].lower()
        return {"results": [m for m in MOVIES if q in m["title"].lower()][:5] or MOVIES[:1]}
    if endpoint == "search/tv":
        q = params["query"].lower()
        return {"results": [m for m in SHOWS if q in m["name"].lower()][:5] or SHOWS[:1]}
    if endpoint == "search/keyword":
        return {"results": [{"id": 4379, "name": params["query"]}]}
    if endpoint.endswith("/keywords"):
        return {"keywords": [{"id": 1, "name": "time travel"}], "results": [{"id": 1, "name": "time travel"}]}
    if endpoint.startswith("movie/") and endpoint.endswith(("recommendations", "similar")):
        return {"results": MOVIES[1:12]}
    if endpoint.startswith("tv/") and endpoint.endswith(("recommendations", "similar")):
        return {"results": SHOWS[1:12]}
    if endpoint == "discover/movie":
        return {"results": MOVIES[8:25]}
    if endpoint == "discover/tv":
        return {"results": SHOWS[5:18]}
    if endpoint in ("movie/popular",):
        return {"results": MOVIES[:10], "total_pages": 3}
    if endpoint in ("tv/popular",):
        return {"results": SHOWS[:10], "total_pages": 3}
    raise AssertionError(f"unexpected TMDB call: {endpoint}")


def llm_up_settings():
    return override_settings(LLM_API_KEY="test", LLM_MODEL="m1")


@patch("movies.tmdb.make_request", side_effect=fake_request)
class FlickFindTests(TestCase):
    def setUp(self):
        cache.clear()

    # ---------- helpers ----------
    def test_genre_ids_become_names(self, _):
        self.assertEqual(
            genre_names_from_ids(["28", "35", "bad", "999"], {28: "Action", 35: "Comedy"}),
            ["Action", "Comedy"],
        )

    # ---------- basic pages ----------
    def test_home_and_health(self, _):
        self.assertEqual(self.client.get("/healthz").content, b"ok")
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ask AI")
        self.assertContains(response, "TMDB")

    # ---------- favourite-based recommendations ----------
    def test_movie_recommendations_without_llm(self, _):
        response = self.client.get("/get-recommendations/", {"title": "Movie 1", "genres": ["878"]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["recommendations"]), 5)
        self.assertNotIn(1, [r["id"] for r in data["recommendations"]])
        pcts = [r["match_percentage"] for r in data["recommendations"]]
        self.assertTrue(all(55 <= p <= 99 for p in pcts), pcts)
        self.assertEqual(pcts, sorted(pcts, reverse=True))

    def test_genre_filter_now_matches(self, _):
        # Before the fix, picking genres never changed any score.
        with_genre = self.client.get(
            "/get-recommendations/", {"title": "Movie 1", "genres": ["878"]}).json()
        scores = [r["genre_score"] for r in with_genre["recommendations"]]
        self.assertTrue(any(s > 0 for s in scores))

    def test_watched_titles_are_hidden(self, _):
        base = self.client.get("/get-recommendations/", {"title": "Movie 1"}).json()
        hide = base["recommendations"][0]["id"]
        response = self.client.get(
            "/get-recommendations/", {"title": "Movie 1", "seen": f"movie:{hide}"}).json()
        self.assertNotIn(hide, [r["id"] for r in response["recommendations"]])

    def test_tv_recommendations(self, _):
        response = self.client.get("/get-tv-recommendations/", {"title": "Tv 101"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["recommendations"]), 5)

    def test_llm_reasons_are_used(self, _):
        fake = {"reasons": {str(i): f"Because reason {i}" for i in range(5)}}
        with llm_up_settings(), patch("movies.agent.chat_json", return_value=fake), \
                patch("movies.agent.llm_enabled", return_value=True):
            data = self.client.get("/get-recommendations/", {"title": "Movie 1"}).json()
        self.assertEqual(data["recommendations"][0]["recommendation_reason"], "Because reason 0")

    # ---------- Ask AI agent ----------
    def test_ask_without_llm_uses_fallback(self, _):
        data = self.client.get("/ask-ai/", {"q": "sci-fi movies about time travel"}).json()
        self.assertFalse(data["ai_used"])
        self.assertEqual(data["interpretation"]["media"], "movie")
        self.assertIn("Science Fiction", data["interpretation"]["genres"])
        self.assertTrue(1 <= len(data["results"]) <= 6)
        self.assertTrue(all(r["media_type"] == "movie" for r in data["results"]))

    def test_ask_with_llm_picks_and_validates(self, _):
        plan = {"media": "tv", "genres": ["Science Fiction"], "keywords": ["time travel"],
                "similar_to": ["Tv 101"], "language": "de", "year_from": 2010, "year_to": 2020,
                "mood": "mind bending"}
        rerank = {"summary": "Mind-bending series for you.",
                  "picks": [{"ref": 0, "reason": "Great fit."}, {"ref": 1, "reason": "Also great."},
                            {"ref": 2, "reason": "Nice."}, {"ref": 2, "reason": "dup should be dropped"},
                            {"ref": 999, "reason": "invented ref must be ignored"},
                            {"ref": 3, "reason": "<b>x</b> ok"}]}
        responses = iter([plan, rerank])
        with patch("movies.agent.chat_json", side_effect=lambda *a, **k: next(responses)), \
                patch("movies.agent.llm_enabled", return_value=True):
            data = self.client.get("/ask-ai/", {"q": "mind-bending series like Tv 101"}).json()
        self.assertTrue(data["ai_used"])
        self.assertEqual(data["summary"], "Mind-bending series for you.")
        self.assertEqual(len(data["results"]), 4)           # dup + invalid dropped
        self.assertEqual(len({r["id"] for r in data["results"]}), 4)
        self.assertTrue(all(r["media_type"] == "tv" for r in data["results"]))
        self.assertNotIn(101, [r["id"] for r in data["results"]])  # the seed title itself

    def test_ask_survives_garbage_llm_output(self, _):
        with patch("movies.agent.chat_json", return_value={"picks": "nonsense"}), \
                patch("movies.agent.llm_enabled", return_value=True):
            data = self.client.get("/ask-ai/", {"q": "comedy movies"}).json()
        self.assertFalse(data["ai_used"])
        self.assertTrue(len(data["results"]) > 0)

    def test_ask_hides_seen_and_rejects_empty(self, _):
        self.assertEqual(self.client.get("/ask-ai/", {"q": "  "}).status_code, 400)
        base = self.client.get("/ask-ai/", {"q": "sci-fi movies", "media": "movie"}).json()
        hide = base["results"][0]["id"]
        again = self.client.get(
            "/ask-ai/", {"q": "sci-fi movies", "media": "movie", "seen": f"movie:{hide}"}).json()
        self.assertNotIn(hide, [r["id"] for r in again["results"]])

    def test_logged_in_library_is_used(self, _):
        user = User.objects.create_user("sam", "s@x.com", "pw12345!")
        self.client.force_login(user)
        base = self.client.get("/ask-ai/", {"q": "sci-fi movies", "media": "movie"}).json()
        hide = base["results"][0]
        SavedTitle.objects.create(user=user, tmdb_id=hide["id"], media_type="movie",
                                  list_type="watched", title=hide["title"])
        again = self.client.get("/ask-ai/", {"q": "sci-fi movies", "media": "movie"}).json()
        self.assertNotIn(hide["id"], [r["id"] for r in again["results"]])

    def test_rate_limit_turns_llm_off_not_the_site(self, _):
        with patch("movies.views.allow_llm", return_value=False):
            data = self.client.get("/ask-ai/", {"q": "comedy movies"}).json()
        self.assertFalse(data["ai_used"])
        self.assertTrue(len(data["results"]) > 0)

    def test_tmdb_down_gives_clean_error(self, _):
        from requests.exceptions import ConnectionError
        with patch("movies.tmdb.make_request", side_effect=ConnectionError("down")):
            self.assertEqual(self.client.get("/ask-ai/", {"q": "comedy"}).status_code, 502)
            self.assertEqual(self.client.get("/get-recommendations/", {"title": "x"}).status_code, 502)
            self.assertEqual(self.client.get("/").status_code, 200)


class LLMClientTests(TestCase):
    def setUp(self):
        cache.clear()

    @override_settings(LLM_API_KEY="", LLM_MODEL="m1")
    def test_no_key_returns_none(self):
        from movies.llm import chat_json
        self.assertIsNone(chat_json("s", "u"))

    @override_settings(LLM_API_KEY="k", LLM_BASE_URL="http://x/v1", LLM_MODEL="bad,good")
    def test_falls_back_to_next_model_and_parses_fenced_json(self):
        from movies.llm import chat_json

        class R:
            def __init__(self, code, body): self.status_code, self._b, self.text = code, body, str(body)
            def json(self): return self._b

        calls = []
        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append(json["model"])
            if json["model"] == "bad":
                return R(429, {"error": "rate limit"})
            return R(200, {"choices": [{"message": {"content": '```json\n{"ok": 1}\n```'}}]})

        with patch("movies.llm._session.post", side_effect=fake_post):
            self.assertEqual(chat_json("s", "u"), {"ok": 1})
        self.assertEqual(calls, ["bad", "good"])
        # second identical call is served from cache
        with patch("movies.llm._session.post", side_effect=AssertionError("should be cached")):
            self.assertEqual(chat_json("s", "u"), {"ok": 1})
