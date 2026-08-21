"""
Shared identifier normalization — one definition used both when *writing*
a person's unique number (xlsx import, manual Register/Edit) and when
*matching* an identifier extracted from a photo folder/zip name against
what's stored, so the two sides can never drift out of sync.
"""
import re


def normalize_id(value) -> str:
    """Uppercase, strip all whitespace/dashes/underscores. Keeps other
    characters (parentheses etc.) as-is — conservative, avoids conflating
    genuinely different IDs just because one happens to be a substring of
    another.

    "P-5091", "p 5091", "P5091"   -> "P5091"   (all the same value)
    "14692040M"                   -> "14692040M" (already separator-free)
    "(NCU) 6282"                  -> "(NCU)6282" (parens kept — a distinct
                                      ID shape, not a formatting variant)
    """
    return re.sub(r'[\s\-_]+', '', str(value or '')).strip().upper()


def digits_only(value) -> str:
    """Strip everything but digits — used for phone comparison ('+91 xxx' ==
    'xxx') and the digit-core fallback match (e.g. token 'CN102573585' has no
    plain digit core worth comparing, but Outsourcing's '0S2069' reduces to
    '2069', matching a bare '2069' found in a filename)."""
    return re.sub(r'\D', '', str(value or ''))
