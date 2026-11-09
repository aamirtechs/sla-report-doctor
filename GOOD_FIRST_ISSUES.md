# Good first issues

Seeded issues for new contributors. File each one on GitHub with the
`good first issue` and `help wanted` labels.

## 1. Support CSV input

Accept a CSV file with columns id, priority, agent, created,
first_response, resolved, status, so teams can feed a spreadsheet
export directly. Empty cells mean the field is absent.

## 2. Add holiday support

Add a `--holidays` JSON file listing dates (YYYY-MM-DD) that count
as non-working days even when they fall on a workday, and exclude
them from business-hours math. Add a test with a holiday on a
weekday.

## 3. Add a per-agent summary table

Print a per-agent table in the text report (tickets, response
breaches, resolution breaches, worst breach in minutes) next to the
existing per-priority breakdown. Keep the JSON shape unchanged.

## 4. Add median and slowest ticket stats

Report the median first-response and resolution times per priority,
plus the single slowest ticket for each metric, in both text and
JSON output. Pending tickets are excluded from these stats.
