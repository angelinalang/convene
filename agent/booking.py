"""
Mock booking backend (ROADMAP.md Phase 2: "real calendar event creation +
reservation draft with approval UI ... mock the booking backend").

No network calls, no real reservation system -- pure functions building a
reservation record through draft -> confirmed, plus a real RFC 5545 .ics
file written to disk. "Approval UI" is out of scope here (dashboard is
untouched per this change's scope decision); approve_reservation() is the
function call that stands in for the UI button, callable from a CLI flag
or directly, same shape either way.

Mirrors convene-dashboard/src/shared/display.ts's buildIcsContent() so the
two stay conceptually consistent if/when the dashboard is wired to the
real protocol later.
"""

import re
from datetime import datetime, timezone
from pathlib import Path


def build_reservation_draft(time_consensus: dict, venue_consensus: dict, attendees: list) -> dict:
    """Merge the time-phase and venue-phase consensus payloads (PROTOCOL.md
    v4 sections 5 and 9) into one draft reservation record."""
    return {
        "status": "draft",
        "event": {
            "label": f"{venue_consensus['label']} — {time_consensus['label']}",
            "date": time_consensus["date"],
            "start_time": time_consensus["start_time"],
            "end_time": time_consensus["end_time"],
            "venue_name": venue_consensus["label"],
            "cuisine": venue_consensus["cuisine"],
            "location": venue_consensus["location"],
            "budget_tier": venue_consensus["budget_tier"],
        },
        "attendees": list(attendees),
    }


def approve_reservation(draft: dict) -> dict:
    """The organizer-approval step. Stands in for a UI "Approve" click --
    a real deployment would gate this behind human confirmation; here it's
    an explicit function call so the pipeline is testable without a
    browser. Returns a new dict; never mutates the draft in place."""
    if draft["status"] != "draft":
        raise ValueError(f"cannot approve a reservation with status={draft['status']!r}")
    return {
        **draft,
        "status": "confirmed",
        "confirmed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _ics_datetime(date: str, time: str) -> str:
    return f"{date.replace('-', '')}T{time.replace(':', '')}00"


def _escape_ics_text(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def build_ics(reservation: dict) -> str:
    """RFC 5545 VEVENT text for a confirmed reservation. Same field
    choices as display.ts's buildIcsContent() (SUMMARY/DTSTART/DTEND/
    DESCRIPTION/LOCATION), just generated server-side."""
    event = reservation["event"]
    dt_start = _ics_datetime(event["date"], event["start_time"])
    dt_end = _ics_datetime(event["date"], event["end_time"])
    dt_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    description = "\n".join(
        f"{key}: {event[key]}" for key in ("cuisine", "budget_tier") if event.get(key)
    )

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Convene//Agent//EN",
        "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:{dt_start}-{dt_stamp}@convene.local",
        f"DTSTAMP:{dt_stamp}",
        f"DTSTART:{dt_start}",
        f"DTEND:{dt_end}",
        f"SUMMARY:{_escape_ics_text(event['label'])}",
    ]
    if description:
        lines.append(f"DESCRIPTION:{_escape_ics_text(description)}")
    if event.get("location"):
        lines.append(f"LOCATION:{_escape_ics_text(event['location'])}")
    lines += ["END:VEVENT", "END:VCALENDAR"]

    return "\r\n".join(lines)


def write_ics_file(reservation: dict, path: str) -> Path:
    """Write build_ics()'s output to disk -- the "real calendar event
    creation" the roadmap asks for: a real .ics file, not a browser
    download."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_ics(reservation), encoding="utf-8", newline="")
    return out_path


def default_ics_path(session_id: str, output_dir: str = "data/output") -> str:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", session_id).strip("-")
    return str(Path(output_dir) / f"reservation_{safe_id or 'session'}.ics")
