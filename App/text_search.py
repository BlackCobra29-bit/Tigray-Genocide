from django.db.models import Q, Value
from django.db.models.functions import Lower
from django.db.models.lookups import IContains


def case_insensitive_contains(query, *fields):
    """Match the query against any field, including on case-sensitive databases."""
    search_term = Lower(Value(query))
    matches = Q()
    for field in fields:
        matches |= Q(IContains(Lower(field), search_term))
    return matches
