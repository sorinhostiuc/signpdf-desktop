"""
SignPDF — Dynamic Variable Substitution
Replaces builtin tags ({date}, {time}, {datetime}, {filename}, {page}, {pages})
and extra profile/context variables in stamp text.

Profile-derived tags (injected via extra_vars):
    {first_name}, {last_name}, {profile}
    {title} = first title, {title2} = second title, {title3} = third, ...
    {org}   = first org,   {org2}   = second org,   {org3}   = third, ...

Custom fields defined in the profile become {tag_name} tags automatically.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Dict, List, Optional


# All supported tags (for UI hints / autocompletion in designer)
BUILTIN_TAGS: List[str] = [
    "{date}", "{time}", "{datetime}",
    "{filename}",
    "{page}", "{pages}",
]
EXTRA_TAGS: List[str] = [
    "{first_name}", "{last_name}",
    "{title}", "{title1}", "{title2}", "{title3}",
    "{organization}", "{organization1}", "{organization2}", "{organization3}",
    "{org}", "{org1}", "{org2}", "{org3}",
    "{email}", "{email1}", "{email2}", "{email3}",
    "{reason}", "{reason1}", "{reason2}", "{reason3}",
    "{logo}", "{logo1}", "{logo2}", "{logo3}",
    "{profile}",
    # Custom fields added by user become additional {tag_name} tags
]
ALL_TAGS: List[str] = BUILTIN_TAGS + EXTRA_TAGS


class VariableResolver:
    """Resolves dynamic variables in stamp text lines."""

    def __init__(
        self,
        filename: str = "",
        page_num: int = 1,
        total_pages: int = 1,
        timestamp: Optional[datetime] = None,
        extra_vars: Optional[Dict[str, str]] = None,
    ):
        self.filename = filename
        self.page_num = page_num
        self.total_pages = total_pages
        self.ts = timestamp or datetime.now()
        self._extra_vars = extra_vars or {}

    def resolve(self, text: str) -> str:
        """Replace all {variable} placeholders in text."""
        replacements = {
            "{date}": self.ts.strftime("%d.%m.%Y"),
            "{time}": self.ts.strftime("%H:%M"),
            "{datetime}": self.ts.strftime("%d.%m.%Y %H:%M"),
            "{filename}": self.filename,
            "{page}": str(self.page_num),
            "{pages}": str(self.total_pages),
        }
        # Merge extra variables (profile tags, custom fields, context)
        for key, val in self._extra_vars.items():
            replacements[f"{{{key}}}"] = str(val) if val else ""

        # Single pass: a value that itself contains a "{tag}" (e.g. a profile
        # field) must not be re-expanded, and substitution must not depend on
        # dict iteration order. Unknown placeholders are left untouched.
        def _sub(match: "re.Match") -> str:
            return replacements.get(match.group(0), match.group(0))

        return re.sub(r"\{[^{}]+\}", _sub, text)
