
import json
import math

from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods

from .models import SavedTitle


@login_required(login_url="login")
@require_http_methods(["GET", "POST", "DELETE"])
def saved_titles_api(request):

    # GET: Return the logged-in user's saved titles.
    if request.method == "GET":
        titles = SavedTitle.objects.filter(user=request.user)

        data = [
            {
                "tmdb_id": item.tmdb_id,
                "media_type": item.media_type,
                "list_type": item.list_type,
                "title": item.title,
                "poster_path": item.poster_path,
                "release_date": item.release_date,
                "vote_average": item.vote_average,
            }
            for item in titles
        ]

        return JsonResponse({"items": data})

    # Read and validate incoming JSON.
    try:
        body = json.loads(request.body or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Invalid JSON data."},
            status=400
        )

    if not isinstance(body, dict):
        return JsonResponse(
            {"error": "Request data must be a JSON object."},
            status=400
        )

    # POST: Save titles to the user's account.
    if request.method == "POST":
        items = body.get("items", [])

        if not isinstance(items, list):
            return JsonResponse(
                {"error": "Items must be a list."},
                status=400
            )

        saved_count = 0

        for item in items:
            if not isinstance(item, dict):
                continue

            try:
                tmdb_id = int(item.get("tmdb_id"))
                media_type = item.get("media_type")
                list_type = item.get("list_type")
                title = str(item.get("title", "")).strip()

                if tmdb_id <= 0 or not title:
                    continue

                if media_type not in ("movie", "tv"):
                    continue

                if list_type not in ("wishlist", "watched"):
                    continue

                vote_average = float(item.get("vote_average") or 0)

                if not math.isfinite(vote_average):
                    vote_average = 0

                SavedTitle.objects.update_or_create(
                    user=request.user,
                    tmdb_id=tmdb_id,
                    media_type=media_type,
                    list_type=list_type,
                    defaults={
                        "title": title[:255],
                        "poster_path": str(
                            item.get("poster_path") or ""
                        )[:255],
                        "release_date": str(
                            item.get("release_date") or ""
                        )[:20],
                        "vote_average": vote_average,
                    }
                )

                saved_count += 1

            except (TypeError, ValueError, OverflowError):
                continue

        return JsonResponse({
            "success": True,
            "saved_count": saved_count,
            "message": "Your library has been saved."
        })

    # DELETE: Remove one title from a specific list.
    if request.method == "DELETE":
        try:
            tmdb_id = int(body.get("tmdb_id"))
            media_type = body.get("media_type")
            list_type = body.get("list_type")

            if tmdb_id <= 0:
                raise ValueError

            if media_type not in ("movie", "tv"):
                raise ValueError

            if list_type not in ("wishlist", "watched"):
                raise ValueError

        except (TypeError, ValueError, OverflowError):
            return JsonResponse(
                {"error": "Invalid title information."},
                status=400
            )

        deleted, _ = SavedTitle.objects.filter(
            user=request.user,
            tmdb_id=tmdb_id,
            media_type=media_type,
            list_type=list_type
        ).delete()

        return JsonResponse({
            "success": True,
            "deleted": deleted > 0
        })
