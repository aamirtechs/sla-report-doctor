# sla-report-doctor
**Live tool:** https://aamirtechs.github.io/sla-report-doctor/ (runs in your browser, no install)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/sla-report-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/sla-report-doctor/issues)

A zero-dependency Python CLI that turns a ticket export into an SLA
compliance report: first-response and resolution rates, a breakdown
by priority and by agent, and the exact list of breached tickets.

Helpdesk products lock SLA reporting behind paid tiers. This tool
works from a plain JSON or CSV export, offline, so a small support team can
run the same report every week without a new subscription.

## Install

Requires Python 3.9 or newer. No dependencies beyond the standard library.

```bash
pip install sla-report-doctor
```

Or run it straight from the source checkout:

```bash
python3 sla_report_doctor.py examples/tickets.json --now 2026-11-03T12:00:00Z
```

## Input format

A JSON list, or an object with a `tickets` list. Each ticket needs
`id`, `priority`, and `created` (ISO datetime). Optional fields:
`first_response`, `resolved`, `status`, `agent`.

```json
[
  {"id": "T-101", "priority": "High", "agent": "Sara",
   "created": "2026-11-02T09:00:00Z",
   "first_response": "2026-11-02T11:30:00Z",
   "resolved": "2026-11-03T10:00:00Z", "status": "resolved"},
  {"id": "T-102", "priority": "Urgent", "agent": "Omar",
   "created": "2026-11-02T09:00:00Z",
   "first_response": "2026-11-02T12:00:00Z", "status": "open"}
]
```

Open tickets are measured against `--now` (default: the current
time), so a ticket sitting past its target counts as breached, not
as invisible.

For a spreadsheet export, save a UTF-8 file with the `.csv` extension and
a header row. The same field names apply; leave optional cells empty
when there is no value. Quote cells that contain commas.

```csv
id,priority,agent,created,first_response,resolved,status
T-1,High,"Team, East",2026-11-02T09:00:00Z,,,open
T-2,Low,,2026-11-03T11:00:00Z,,2026-11-03T11:15:00Z,resolved
```

```bash
python3 sla_report_doctor.py tickets.csv --now 2026-11-03T12:00:00Z
```

## Default targets

Minutes, overridable with a `--policy` JSON file:

| Priority | First response | Resolution |
| --- | --- | --- |
| Urgent | 120 | 480 |
| High | 240 | 1440 |
| Normal | 480 | 4320 |
| Low | 2880 | 10080 |

## Usage

```bash
python3 sla_report_doctor.py examples/tickets.json --now 2026-11-03T12:00:00Z
```

Captured output:

```
T-101 [high] agent Sara: first response 150 min (MET, target 240), resolution 1500 min (BREACHED, target 1440)
T-102 [urgent] agent Omar: first response 180 min (BREACHED, target 120), resolution still open (BREACHED, target 480)
T-103 [low] agent Sara: first response no reply yet (PENDING, target 2880), resolution still open (PENDING, target 10080)

Tickets: 3
First response compliance: 50.0% (met 1, breached 1)
Resolution compliance: 0.0% (met 0, breached 2)
  high: 1 tickets, first response 100.0%, resolution 0.0%
  low: 1 tickets, first response n/a, resolution n/a
  urgent: 1 tickets, first response 0.0%, resolution 0.0%
Breached tickets: T-101, T-102
```

Most SLAs only count business hours. Pass `--business-hours` and
the same tickets measure differently: T-101's resolution drops from
1500 wall-clock minutes to 540 business minutes (Monday 09:00-17:00
plus Tuesday 09:00-10:00) and moves from BREACHED to MET:

```bash
python3 sla_report_doctor.py examples/tickets.json --now 2026-11-03T12:00:00Z --business-hours 09:00-17:00
```

Captured output (first lines):

```
T-101 [high] agent Sara: first response 150 min (MET, target 240), resolution 540 min (MET, target 1440)
T-102 [urgent] agent Omar: first response 180 min (BREACHED, target 120), resolution still open (BREACHED, target 480)
```

Use it as a CI gate: `--check` exits 1 when any ticket breached
either SLA (exit 1 on the example above). `--json` emits the full
report as JSON, `--priority` and `--agent` filter the report, and
`--out` writes it to a file.

## Options

| Flag | Meaning |
| --- | --- |
| `--policy` | JSON policy file {priority: {first_response, resolution}} in minutes |
| `--business-hours` | Count only minutes inside "HH:MM-HH:MM", e.g. "09:00-17:00" |
| `--workdays` | ISO weekday numbers counted as workdays (default 1,2,3,4,5) |
| `--now` | Reference time for open tickets, ISO datetime (default: now) |
| `--priority` | Only report this priority |
| `--agent` | Only report this agent |
| `--json` | Emit JSON instead of text |
| `--check` | Exit 1 if any ticket breached either SLA |
| `--out` | Write the report to a file |

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Tests cover JSON and CSV input, evaluation states (MET, BREACHED, PENDING),
business-hours math including weekend exclusion, summary rates and
breach lists, and CLI behavior including exit codes, filters, and
policy files.

## License

MIT. See [LICENSE](LICENSE).
