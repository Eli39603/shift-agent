"""Sharing a published schedule: a ready WhatsApp message. The link only opens WhatsApp with the
text filled in; the manager picks the group and sends it."""

from __future__ import annotations

import datetime as dt
import urllib.parse
from collections import Counter

import core


def short_names() -> dict[int, str]:
    """First names, or the full name when two employees share the first one."""
    staff = core.employees()
    first = Counter(e["name"].split()[0] for e in staff)
    return {e["employee_id"]: e["name"] if first[e["name"].split()[0]] > 1 else e["name"].split()[0] for e in staff}


def schedule_text(week: dt.date, assign: dict) -> str:
    """The week as a WhatsApp message: a bold line per day, then who works each shift."""
    names = short_names()
    lines = [f"*סידור משמרות {week:%d.%m} עד {week + dt.timedelta(days=6):%d.%m}*",
             f"בכל משמרת: {' / '.join(core.POST_HE[p] for p in core.POSTS)}"]
    for d in core.DAYS:
        lines += ["", f"*{core.DAY_HE[d]} {core.day_date(week, d):%d.%m}*"]
        for s in core.SHIFTS:
            who = [names.get(assign.get((d, s, p)), "—") for p in core.POSTS]
            lines.append(f"{core.SHIFT_HE[s]}: {' / '.join(who)}")
    return "\n".join(lines)


def whatsapp_url(text: str) -> str:
    return "https://wa.me/?text=" + urllib.parse.quote(text)
