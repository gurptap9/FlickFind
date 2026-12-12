
from django.db import models
from django.conf import settings


class Movie(models.Model):
    title = models.CharField(max_length=200)
    genre = models.CharField(max_length=100)
    release_year = models.PositiveIntegerField()
    rating = models.DecimalField(
        max_digits=3,
        decimal_places=1
    )
    description = models.TextField(blank=True)
    content_type = models.CharField(max_length=20)

    def __str__(self):
        return self.title


class SavedTitle(models.Model):

    LIST_CHOICES = [
        ("wishlist", "Wishlist"),
        ("watched", "Watched"),
    ]

    MEDIA_CHOICES = [
        ("movie", "Movie"),
        ("tv", "TV Show"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_titles"
    )

    tmdb_id = models.PositiveIntegerField()
    media_type = models.CharField(
        max_length=10,
        choices=MEDIA_CHOICES
    )
    list_type = models.CharField(
        max_length=10,
        choices=LIST_CHOICES
    )

    title = models.CharField(max_length=255)
    poster_path = models.CharField(
        max_length=255,
        blank=True
    )
    release_date = models.CharField(
        max_length=20,
        blank=True
    )
    vote_average = models.FloatField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "user",
                    "tmdb_id",
                    "media_type",
                    "list_type"
                ],
                name="unique_user_saved_title"
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} - {self.user.username}"
