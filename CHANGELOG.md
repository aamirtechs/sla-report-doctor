# Changelog

## 1.0.0 - 2026-11-03

Initial release.

* First-response and resolution compliance against per-priority
  targets, with MET, BREACHED, and PENDING states.
* Open tickets measured against a reference time, so overdue open
  tickets count as breached.
* Optional business-hours clock (configurable window and workdays)
  instead of wall-clock time.
* Breakdowns by priority and by agent, plus a breached ticket list.
* Custom targets via a --policy JSON file; --priority and --agent
  filters; --json output; --check CI gate; --out file output.
* Zero dependencies, Python 3.9 or newer.
