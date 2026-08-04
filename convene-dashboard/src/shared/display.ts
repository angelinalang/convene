// Shared display helpers for BOTH views. Pure functions, no React.

import type { ProposalDetails, ProposalTrack } from "./types";

// Stable color per sender, so each participant reads consistently
// throughout the conversation without hardcoding names anywhere.
const AVATAR_PALETTE = [
  "#e05a4e", "#3f8efc", "#2ea86b", "#c084fc", "#e0a53f", "#3fb8c4", "#d1449b",
];

export function colorForSender(id: string): string {
  let hash = 0;
  for (let i = 0; i < id.length; i++) {
    hash = (hash * 31 + id.charCodeAt(i)) >>> 0;
  }
  return AVATAR_PALETTE[hash % AVATAR_PALETTE.length];
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export function destinationLabel(to: string | null | undefined): string {
  if (!to || to === "*") {
    return "everyone";
  }
  return to;
}

export function formatProposalWhen(p: ProposalDetails): string {
  const parts: string[] = [];
  if (p.date) parts.push(p.date);
  if (p.start_time) {
    parts.push(p.end_time ? `${p.start_time}\u2013${p.end_time}` : p.start_time);
  }
  return parts.join(" \u00b7 ");
}

export function averageScore(track: ProposalTrack): number | null {
  const values = Object.values(track.scores).map((s) => s.score);
  if (values.length === 0) return null;
  return values.reduce((a, b) => a + b, 0) / values.length;
}

// --- .ics generation -------------------------------------------------
//
// Pure client-side, generic RFC 5545 formatting -- doesn't depend on the
// provisional payload shapes beyond needing a date/start_time (and
// ideally end_time/details). Whatever shape Sanket's real consensus
// event ends up being, as long as it carries a date + time + label,
// this keeps working unchanged.
//
// `date`/`start_time`/`end_time` are treated as floating local time (no
// timezone/UTC conversion) -- there's no timezone info anywhere in the
// fixtures or transport today, so the safest assumption is "whatever
// timezone the calendar app opening this is already in."

function pad2(n: number): string {
  return n.toString().padStart(2, "0");
}

function icsDateTime(date?: string, time?: string): string | null {
  if (!date || !time) return null;
  const [y, m, d] = date.split("-");
  const [hh, mm] = time.split(":");
  if (!y || !m || !d || !hh || !mm) return null;
  return `${y}${m}${d}T${hh}${mm}00`;
}

function escapeIcsText(text: string): string {
  return text
    .replace(/\\/g, "\\\\")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,")
    .replace(/\n/g, "\\n");
}

export function buildIcsContent(plan: ProposalDetails): string {
  const dtStart = icsDateTime(plan.date, plan.start_time);
  const dtEnd = icsDateTime(plan.date, plan.end_time) ?? dtStart;

  const now = new Date();
  const dtStamp =
    `${now.getUTCFullYear()}${pad2(now.getUTCMonth() + 1)}${pad2(now.getUTCDate())}` +
    `T${pad2(now.getUTCHours())}${pad2(now.getUTCMinutes())}${pad2(now.getUTCSeconds())}Z`;

  const description = plan.details
    ? Object.entries(plan.details).map(([k, v]) => `${k}: ${v}`).join("\n")
    : "";
  const location = plan.details?.location ?? "";

  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Convene//Dashboard//EN",
    "CALSCALE:GREGORIAN",
    "BEGIN:VEVENT",
    `UID:${plan.id}-${now.getTime()}@convene.local`,
    `DTSTAMP:${dtStamp}`,
    dtStart && `DTSTART:${dtStart}`,
    dtEnd && `DTEND:${dtEnd}`,
    `SUMMARY:${escapeIcsText(plan.label)}`,
    description && `DESCRIPTION:${escapeIcsText(description)}`,
    location && `LOCATION:${escapeIcsText(location)}`,
    "END:VEVENT",
    "END:VCALENDAR",
  ].filter((line): line is string => !!line);

  // RFC 5545 requires CRLF line endings.
  return lines.join("\r\n");
}

export function icsDownloadHref(plan: ProposalDetails): string {
  return `data:text/calendar;charset=utf-8,${encodeURIComponent(buildIcsContent(plan))}`;
}

export function icsFileName(plan: ProposalDetails): string {
  const safe = plan.label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return `${safe || plan.id}.ics`;
}
