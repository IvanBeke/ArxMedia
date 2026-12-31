from django.db.models import Count, Q

from tracking.models import Rating

from .anime_manga import visible_entries

RATING_SCORES = range(1, 11)


def _score_counts(rows):
    return rows.aggregate(**{f'score_{score}': Count('id', filter=Q(score=score)) for score in RATING_SCORES})


def rating_stats(user_id):
    """Ratings count, average and the number of ratings per score (1-10), anime and manga scores included."""
    counts = [_score_counts(Rating.objects.filter(user_id=user_id)), _score_counts(visible_entries(user_id))]
    distribution = [sum(row[f'score_{score}'] for row in counts) for score in RATING_SCORES]
    ratings_count = sum(distribution)
    total = sum(score * count for score, count in zip(RATING_SCORES, distribution, strict=True))
    return {
        'ratings_count': ratings_count,
        # Halves round up, unlike `round`.
        'average_rating': int(total * 10 / ratings_count + 0.5) / 10 if ratings_count else None,
        'rating_distribution': distribution,
    }
