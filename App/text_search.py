import re

from django.db.models import Q, Value
from django.db.models.functions import Lower
from django.db.models.lookups import IContains, IRegex


class _SearchLower(Lower):
    def as_mysql(self, compiler, connection, **extra_context):
        # Legacy Latin-1 columns (e.g. woreda and author names) cannot
        # compare directly with a Ge'ez search pattern on MySQL/MariaDB.
        return super().as_sql(
            compiler,
            connection,
            template="LOWER(CONVERT(%(expressions)s USING utf8mb4))",
            **extra_context,
        )


def case_insensitive_contains(query, *fields):
    """Match the query against any field, including on case-sensitive databases."""
    search_term = Lower(Value(query))
    matches = Q()
    for field in fields:
        matches |= Q(IContains(_SearchLower(field), search_term))
    return matches


def case_insensitive_whole_word(query, *fields):
    """Match a literal word or phrase bounded by punctuation, whitespace or text edges."""
    pattern = rf'(?<!\w){re.escape(query)}(?!\w)'
    matches = Q()
    for field in fields:
        matches |= Q(IRegex(_SearchLower(field), pattern))
    return matches
