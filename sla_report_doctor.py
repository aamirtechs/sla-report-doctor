#!/usr/bin/env python3
"""sla-report-doctor: SLA compliance reports from a ticket export.

A zero-dependency Python CLI for support teams. Feed it a JSON or CSV export
of tickets and it reports first-response and resolution compliance
against per-priority targets, names every breached ticket, and breaks
the numbers down by priority and by agent.

Helpdesk products lock SLA reporting behind paid tiers. This tool
works from a plain export, offline, so a small team can run the same
report every week without a new subscription.

Input is a CSV file, a JSON list, or an object with a "tickets" list. Each ticket
needs "id", "priority", and "created" (ISO datetime). Optional fields:
"first_response", "resolved", "status", "agent".

    {"id": "T-101", "priority": "High", "agent": "Sara",
     "created": "2026-11-02T09:00:00Z",
     "first_response": "2026-11-02T11:30:00Z",
     "resolved": "2026-11-03T10:00:00Z", "status": "resolved"}

Default targets (minutes), overridable with a --policy JSON file:

    Urgent: first response 120, resolution 480
    High:   first response 240, resolution 1440
    Normal: first response 480, resolution 4320
    Low:    first response 2880, resolution 10080

By default elapsed time is wall-clock time. Pass --business-hours
"09:00-17:00" (with --workdays, default Mon-Fri) to count only minutes
inside those windows, which is how most SLAs are actually written.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, time, timedelta, timezone

DEFAULT_POLICY = {
    "urgent": {"first_response": 120, "resolution": 480},
    "high": {"first_response": 240, "resolution": 1440},
    "normal": {"first_response": 480, "resolution": 4320},
    "low": {"first_response": 2880, "resolution": 10080},
}

RESOLVED_STATUSES = {"resolved", "closed", "solved", "done"}


def parse_time(value, field):
    """Parse an ISO datetime; naive values are treated as UTC."""
    if not isinstance(value, str):
        raise ValueError("field %r must be an ISO datetime string" % field)
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        result = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("field %r is not a valid ISO datetime: %r" % (field, value))
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result


def parse_hhmm(value, field):
    """Parse an HH:MM clock time."""
    try:
        hour, minute = value.split(":")
        return time(int(hour), int(minute))
    except (ValueError, AttributeError):
        raise ValueError("field %r must look like HH:MM, got %r" % (field, value))


def business_minutes(start, end, day_start, day_end, workdays):
    """Minutes between start and end that fall inside business windows."""
    if end <= start:
        return 0
    total = 0
    day = start.date()
    last = end.date()
    while day <= last:
        if day.isoweekday() in workdays:
            window_start = datetime.combine(day, day_start, tzinfo=start.tzinfo)
            window_end = datetime.combine(day, day_end, tzinfo=start.tzinfo)
            low = max(start, window_start)
            high = min(end, window_end)
            if high > low:
                total += int((high - low).total_seconds() // 60)
        day += timedelta(days=1)
    return total


def elapsed_minutes(start, end, business):
    """Elapsed minutes between two datetimes, wall-clock or business."""
    if business is None:
        return int((end - start).total_seconds() // 60)
    return business_minutes(start, end, business[0], business[1], business[2])


def load_csv_tickets(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        try:
            headers = reader.fieldnames or []
            if not {"id", "priority", "created"}.issubset(headers):
                raise ValueError("CSV header must include id, priority and created")
            if len(set(headers)) != len(headers):
                raise ValueError("duplicate CSV column name")
            records = []
            for row in reader:
                if None in row:
                    raise ValueError("extra CSV cells at line %d" % reader.line_num)
                # A blank resolved cell must not mark an open ticket as resolved.
                records.append({key: value for key, value in row.items() if value})
            return records
        except csv.Error as exc:
            raise ValueError("invalid ticket CSV: %s" % exc) from exc


def load_tickets(path):
    """Read a JSON or CSV ticket export and return a list of dicts."""
    if str(path).lower().endswith(".csv"):
        return load_csv_tickets(path)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data, dict):
        data = data.get("tickets")
    if not isinstance(data, list):
        raise ValueError("input must be a JSON list or an object with a 'tickets' list")
    for index, record in enumerate(data):
        if not isinstance(record, dict):
            raise ValueError("ticket at index %d is not an object" % index)
    return data


def load_policy(path):
    """Read a policy JSON file: {priority: {first_response, resolution}}."""
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise ValueError("policy file must be a JSON object")
    policy = {}
    for key, value in raw.items():
        if not isinstance(value, dict):
            raise ValueError("policy entry %r must be an object" % key)
        try:
            policy[key.lower()] = {
                "first_response": int(value["first_response"]),
                "resolution": int(value["resolution"]),
            }
        except (KeyError, TypeError, ValueError):
            raise ValueError("policy entry %r needs first_response and resolution minutes"
                             % key)
    return policy


def evaluate_ticket(record, policy, now, business):
    """Evaluate one ticket against the policy. Returns a result dict."""
    label = record.get("id") or record.get("ticket_id") or "?"
    if "created" not in record:
        raise ValueError("ticket %s is missing 'created'" % label)
    created = parse_time(record["created"], "created")
    priority = str(record.get("priority", "normal")).lower()
    if priority not in policy:
        raise ValueError("ticket %s has unknown priority %r" % (label, priority))
    targets = policy[priority]
    status = str(record.get("status", "")).lower()
    is_resolved = status in RESOLVED_STATUSES or "resolved" in record

    first_response = None
    if record.get("first_response"):
        first_response = parse_time(record["first_response"], "first_response")
        if first_response < created:
            raise ValueError("ticket %s first_response is before created" % label)
    resolved = None
    if record.get("resolved"):
        resolved = parse_time(record["resolved"], "resolved")
        if resolved < created:
            raise ValueError("ticket %s resolved is before created" % label)

    result = {
        "id": str(label),
        "priority": priority,
        "agent": record.get("agent"),
        "first_response_target": targets["first_response"],
        "resolution_target": targets["resolution"],
    }
    if first_response is not None:
        minutes = elapsed_minutes(created, first_response, business)
        result["first_response_minutes"] = minutes
        result["response_status"] = "MET" if minutes <= targets["first_response"] else "BREACHED"
    else:
        observation = resolved or now
        minutes = elapsed_minutes(created, observation, business)
        result["first_response_minutes"] = None
        if is_resolved:
            result["response_status"] = "BREACHED"
        elif minutes > targets["first_response"]:
            result["response_status"] = "BREACHED"
        else:
            result["response_status"] = "PENDING"
    if resolved is not None:
        minutes = elapsed_minutes(created, resolved, business)
        result["resolution_minutes"] = minutes
        result["resolution_status"] = "MET" if minutes <= targets["resolution"] else "BREACHED"
    else:
        minutes = elapsed_minutes(created, now, business)
        result["resolution_minutes"] = None
        if minutes > targets["resolution"]:
            result["resolution_status"] = "BREACHED"
        else:
            result["resolution_status"] = "PENDING"
    return result


def summarize(results):
    """Aggregate compliance counts and per-priority breakdowns."""
    def compliance(key):
        decided = [r for r in results if r[key] in ("MET", "BREACHED")]
        met = sum(1 for r in decided if r[key] == "MET")
        breached = len(decided) - met
        rate = round(100.0 * met / len(decided), 1) if decided else None
        return {"met": met, "breached": breached, "rate": rate}

    summary = {
        "tickets": len(results),
        "first_response": compliance("response_status"),
        "resolution": compliance("resolution_status"),
    }
    by_priority = {}
    for priority in sorted({r["priority"] for r in results}):
        subset = [r for r in results if r["priority"] == priority]
        by_priority[priority] = {
            "tickets": len(subset),
            "first_response": compliance_subset(subset, "response_status"),
            "resolution": compliance_subset(subset, "resolution_status"),
        }
    summary["by_priority"] = by_priority
    by_agent = {}
    for agent in sorted({r["agent"] for r in results if r.get("agent")}):
        subset = [r for r in results if r["agent"] == agent]
        by_agent[agent] = {
            "tickets": len(subset),
            "response_breaches": sum(1 for r in subset if r["response_status"] == "BREACHED"),
            "resolution_breaches": sum(1 for r in subset if r["resolution_status"] == "BREACHED"),
        }
    summary["by_agent"] = by_agent
    summary["breaches"] = [
        {"id": r["id"], "priority": r["priority"],
         "response": r["response_status"], "resolution": r["resolution_status"]}
        for r in results
        if r["response_status"] == "BREACHED" or r["resolution_status"] == "BREACHED"
    ]
    return summary


def compliance_subset(subset, key):
    decided = [r for r in subset if r[key] in ("MET", "BREACHED")]
    met = sum(1 for r in decided if r[key] == "MET")
    rate = round(100.0 * met / len(decided), 1) if decided else None
    return {"met": met, "breached": len(decided) - met, "rate": rate}


def render_text(results, summary):
    """Render the human readable report."""
    lines = []
    for result in results:
        fr = result["first_response_minutes"]
        fr_text = "%d min" % fr if fr is not None else "no reply yet"
        res = result["resolution_minutes"]
        res_text = "%d min" % res if res is not None else "still open"
        lines.append(
            "%s [%s]%s: first response %s (%s, target %d), resolution %s (%s, target %d)"
            % (result["id"], result["priority"],
               " agent %s" % result["agent"] if result.get("agent") else "",
               fr_text, result["response_status"], result["first_response_target"],
               res_text, result["resolution_status"], result["resolution_target"]))
    lines.append("")
    lines.append("Tickets: %d" % summary["tickets"])
    for key, label in (("first_response", "First response"), ("resolution", "Resolution")):
        block = summary[key]
        rate = "%s%%" % block["rate"] if block["rate"] is not None else "n/a"
        lines.append("%s compliance: %s (met %d, breached %d)"
                     % (label, rate, block["met"], block["breached"]))
    for priority, block in summary["by_priority"].items():
        fr_rate = "%s%%" % block["first_response"]["rate"] \
            if block["first_response"]["rate"] is not None else "n/a"
        res_rate = "%s%%" % block["resolution"]["rate"] \
            if block["resolution"]["rate"] is not None else "n/a"
        lines.append("  %s: %d tickets, first response %s, resolution %s"
                     % (priority, block["tickets"], fr_rate, res_rate))
    if summary["breaches"]:
        lines.append("Breached tickets: %s"
                     % ", ".join(b["id"] for b in summary["breaches"]))
    return "\n".join(lines) + "\n"


def build_parser():
    parser = argparse.ArgumentParser(
        prog="sla-report-doctor",
        description="Report SLA compliance from a ticket export.")
    parser.add_argument("input", help="JSON or CSV file with tickets")
    parser.add_argument("--policy", default=None,
                        help="JSON policy file {priority: {first_response, resolution}} in minutes")
    parser.add_argument("--business-hours", default=None,
                        help='count only minutes inside "HH:MM-HH:MM", e.g. "09:00-17:00"')
    parser.add_argument("--workdays", default="1,2,3,4,5",
                        help="ISO weekday numbers counted as workdays (default 1,2,3,4,5)")
    parser.add_argument("--now", default=None,
                        help="reference time for open tickets, ISO datetime (default: now)")
    parser.add_argument("--priority", default=None, help="only report this priority")
    parser.add_argument("--agent", default=None, help="only report this agent")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument("--check", action="store_true",
                        help="exit 1 if any ticket breached either SLA")
    parser.add_argument("--out", default=None, help="write the report to this file")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        policy = dict(DEFAULT_POLICY)
        if args.policy:
            policy.update(load_policy(args.policy))
        business = None
        if args.business_hours:
            try:
                start_text, end_text = args.business_hours.split("-", 1)
            except ValueError:
                raise ValueError('--business-hours must look like "09:00-17:00"')
            day_start = parse_hhmm(start_text.strip(), "business-hours start")
            day_end = parse_hhmm(end_text.strip(), "business-hours end")
            if day_end <= day_start:
                raise ValueError("business-hours end must be after start")
            workdays = set()
            for part in args.workdays.split(","):
                day = int(part.strip())
                if day < 1 or day > 7:
                    raise ValueError("workdays must be ISO weekday numbers 1-7")
                workdays.add(day)
            business = (day_start, day_end, workdays)
        now = parse_time(args.now, "now") if args.now else datetime.now(timezone.utc)
        records = load_tickets(args.input)
        results = []
        for record in records:
            if args.priority and str(record.get("priority", "")).lower() != args.priority.lower():
                continue
            if args.agent and record.get("agent") != args.agent:
                continue
            results.append(evaluate_ticket(record, policy, now, business))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    summary = summarize(results)
    if args.json:
        output = json.dumps({"tickets": results, "summary": summary}, indent=2) + "\n"
    else:
        output = render_text(results, summary)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(output)
    else:
        sys.stdout.write(output)
    if args.check and summary["breaches"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
