"""Command line: python3 -B -m schedule_logic_check --tasks FILE --links FILE --status-date YYYY-MM-DD [options]."""

import json
import sys
from typing import Callable, Dict, List, Optional, TextIO

from . import model, rules

USAGE = "expected --tasks FILE --links FILE --status-date YYYY-MM-DD [--detail-window-end YYYY-MM-DD] [--json]"
FLAGS = ("--tasks", "--links", "--status-date", "--detail-window-end")


def read_file(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read(model.MAX_BYTES + 1)
    except OSError:
        raise model.InputError("cannot read %s" % path)


def parse_args(argv: List[str]) -> Dict[str, str]:
    values: Dict[str, str] = {}
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--json" and arg not in values:
            values[arg] = "1"
        elif arg in FLAGS and index + 1 < len(argv) and arg not in values:
            index += 1
            values[arg] = argv[index]
        else:
            raise model.InputError(USAGE)
        index += 1
    if "--tasks" not in values or "--links" not in values or "--status-date" not in values:
        raise model.InputError(USAGE)
    return values


def render(report: rules.Report, as_json: bool) -> str:
    errors = sum(1 for f in report.findings if f.severity == "error")
    warnings = sum(1 for f in report.findings if f.severity == "warning")
    if as_json:
        data = {
            "population": report.population,
            "findings": [f._asdict() for f in report.findings],
            "metrics": [m._asdict() for m in report.metrics],
            "summary": {"rows": report.rows, "links": report.links, "errors": errors, "warnings": warnings},
        }
        return json.dumps(data, indent=2) + "\n"
    lines = ["%s %s: %s: %s" % (f.check, f.subject, f.severity, f.message) for f in report.findings]
    if not lines:
        lines.append("no findings")
    lines.append("")
    lines.extend(report.population)
    for m in report.metrics:
        lines.append("metric %s | %s | %s | %s | %s | %s" % (m.name, m.section, m.population, m.value, m.limit, m.status))
    lines.append("note: metrics are prompts for questions, not compliance verdicts (PAM 200.1 §4.0); no critical path is computed")
    lines.append("summary rows=%d links=%d errors=%d warnings=%d" % (report.rows, report.links, errors, warnings))
    return "\n".join(lines) + "\n"


def main(argv: List[str], out: TextIO, err: TextIO, loader: Optional[Callable[[str], bytes]] = None) -> int:
    """Return the exit code. `loader` maps a path to bytes; tests pass in-memory files."""
    read = loader or read_file
    try:
        values = parse_args(argv)
        status = model.parse_date(values["--status-date"], "--status-date")
        window = model.parse_date(values["--detail-window-end"], "--detail-window-end") if "--detail-window-end" in values else None
        tasks = model.load_tasks(read(values["--tasks"]))
        links = model.load_links(read(values["--links"]), {task.id for task in tasks})
    except model.InputError as exc:
        err.write("error: %s\n" % exc)
        return 2
    report = rules.check_all(tasks, links, rules.Options(status, window))
    out.write(render(report, "--json" in values))
    return 1 if any(f.severity == "error" for f in report.findings) else 0


def main_cli() -> int:
    """Console-script entry point: UTF-8 streams, then main on the process arguments."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    return main(sys.argv[1:], sys.stdout, sys.stderr)
