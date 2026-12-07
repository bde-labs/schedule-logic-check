# schedule-logic-check

Find dangling logic, loops, invalid dates and DCMA 14-point warning signs in a schedule exported as two CSV files.

[![Checks](https://github.com/bde-labs/schedule-logic-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/schedule-logic-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/schedule-logic-check schedule-logic-check --tasks path/to/tasks_broken.csv --links path/to/links_broken.csv --status-date 2026-12-01

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/schedule-logic-check
schedule-logic-check --tasks path/to/tasks_broken.csv --links path/to/links_broken.csv --status-date 2026-12-01

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/schedule-logic-check.git && cd schedule-logic-check
python3 -B -m schedule_logic_check --tasks samples/tasks_broken.csv --links samples/links_broken.csv --status-date 2026-12-01
python3 -B -m schedule_logic_check --tasks samples/tasks_clean.csv --links samples/links_clean.csv --status-date 2026-12-01 --detail-window-end 2027-01-31
bash check
```

Output of `python3 -B -m schedule_logic_check --tasks samples/tasks_broken.csv --links samples/links_broken.csv --status-date 2026-12-01` (exit code 1) (findings trimmed; the full run prints info lines as well):

```text
dcma-metrics missing-logic: warning: incomplete tasks missing a predecessor or a successor: 2 of 14 (14.3%), over the limit (max 5%, PAM 200.1 §4.1); items: T12, T13
invalid-dates T2: error: actual finish without an actual start (PAM 200.1 §4.9)
dangling-start T4: warning: every predecessor link is FF or SF, so no link drives its start (GAO-16-89G BP2)
circular C1: error: tasks C1, C2, C3 form a loop, for example C1 -> C2 -> C3 -> C1 (GAO-16-89G BP2)
redundant T9->T11: warning: FS link is redundant: the FS path T9 -> T10 -> T11 already exists (GAO-16-89G BP2)
summary rows=20 links=20 errors=4 warnings=11
```

An offline reader for a **made-up** construction schedule exported as two CSV files (tasks and links). It prints the schedule-quality warning signs US government auditors use, and it catches the "dangling" logic that the DCMA 14-point count cannot see. It reads two files and contacts nothing.

```
python3 -B -m schedule_logic_check --tasks tasks.csv --links links.csv --status-date 2026-12-01 [--detail-window-end 2027-01-31] [--json]
bash check
```

`bash check` runs the unit tests and the tool on the committed samples (all invented; a homebuilding schedule modelled on the grading, driveway and landscaping sequence in GAO's guide).

## What it reports

One line per finding, `<check-id> <subject>: <severity>: <message>`, then the population counts and a metrics table; each metric row names its source section and the population it counted. Exit 1 if any finding is an `error`, 0 otherwise, 2 for unusable input.

- **Population** (DCMA-EA PAM 200.1 §4.0): incomplete tasks only. Completed, `loe`, `summary` and `milestone` rows are excluded and the excluded counts are printed.
- **DCMA metrics** (warnings): §4.1 missing logic, §4.2 leads, §4.3 lags, §4.4 FS share (each SF link is listed), §4.5 hard constraints (MSO, MFO, SNLT, FNLT only), §4.6 high float (over 44 working days), §4.7 negative float, §4.8 high duration (`not computed` without `--detail-window-end`, because the pamphlet gives no number for the window) and BEI §3.1.2.4.
- **Invalid dates** (error, §4.9) and **GAO-16-89G Best Practice 2 logic**: `open-end`, `dangling-start`, `dangling-finish`, `circular` (error) and `redundant`.

## BEI: the printed formula conflicts with the text

PAM 200.1 §3.1.2.4 says in prose that BEI compares the cumulative tasks completed with the cumulative tasks whose baseline finish is on or before the reporting period, and that tasks missing a baseline finish date are in the denominator. Its numbered steps divide "Total number of tasks completed" by the "Baseline Count". The printed formula shows a denominator of "Total # of Tasks Completed Before Now + Total # of Tasks Missing Baseline Finish Date", which is a different quantity. This tool follows the prose and the numbered steps.

## Limits (please read)

- The metrics are **prompts for questions, not compliance verdicts**. PAM 200.1 §4.0 says a red metric "is not in and of itself synonymous with failure but rather an indicator or a catalyst to dig deeper".
- It does **not compute a critical path**: no calendar maths and no forward or backward pass; float is read as exported. It does not read P6 XER or MS Project files, or cover §4.10 to §4.13.
- Sample data is synthetic and no code was copied from any schedule tool. Sources: DCMA-EA PAM 200.1 (October 2012) and GAO-16-89G (December 2015), both US Government works.

## Contributing

Bug reports, new synthetic samples and rule corrections with a cited source are welcome.
Open an issue at https://github.com/bde-labs/schedule-logic-check/issues or start a thread at https://github.com/bde-labs/schedule-logic-check/discussions.
Run `bash check` before you send a pull request; it must exit 0.
