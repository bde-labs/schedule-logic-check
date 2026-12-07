"""Load and validate the tasks CSV and the links CSV in memory. Nothing here touches the disk."""

import csv
import datetime
import io
import re
from typing import Dict, List, NamedTuple, Optional, Set

MAX_BYTES = 1048576
MAX_TASKS = 1000
MAX_LINKS = 3000
TASK_COLUMNS = (
    "id", "name", "type", "duration_wd", "pct_complete", "baseline_start", "baseline_finish",
    "forecast_start", "forecast_finish", "actual_start", "actual_finish", "total_float_wd",
    "constraint", "justification",
)
LINK_COLUMNS = ("pred", "succ", "type", "lag_wd")
TASK_TYPES = ("task", "milestone", "summary", "loe")
CONSTRAINTS = ("", "ASAP", "SNET", "FNET", "MSO", "MFO", "SNLT", "FNLT")
HARD_CONSTRAINTS = ("MSO", "MFO", "SNLT", "FNLT")
LINK_TYPES = ("FS", "SS", "FF", "SF")
ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
INT_PATTERN = re.compile(r"^-?[0-9]{1,6}$")
DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class InputError(Exception):
    """Unusable input; the CLI prints it after `error: ` and exits 2."""


class Task(NamedTuple):
    id: str
    type: str
    duration: Optional[int]
    pct: int
    baseline_start: Optional[datetime.date]
    baseline_finish: Optional[datetime.date]
    forecast_start: Optional[datetime.date]
    forecast_finish: Optional[datetime.date]
    actual_start: Optional[datetime.date]
    actual_finish: Optional[datetime.date]
    total_float: Optional[int]
    constraint: str
    justification: str

    @property
    def complete(self) -> bool:
        return self.pct == 100 or self.actual_finish is not None


class Link(NamedTuple):
    pred: str
    succ: str
    type: str
    lag: int


def parse_date(text: str, what: str) -> datetime.date:
    if not DATE_PATTERN.match(text):
        raise InputError("%s must be a date like 2026-12-01" % what)
    try:
        return datetime.date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        raise InputError("%s is not a real date" % what)


def parse_int(text: str, what: str, low: int, high: int) -> int:
    if not INT_PATTERN.match(text) or not low <= int(text) <= high:
        raise InputError("%s must be a whole number from %d to %d" % (what, low, high))
    return int(text)


def read_rows(label: str, data: bytes, columns: tuple, max_rows: int) -> List[Dict[str, str]]:
    if len(data) > MAX_BYTES:
        raise InputError("%s file is over %d bytes" % (label, MAX_BYTES))
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError("%s file is not UTF-8" % label)
    rows: List[Dict[str, str]] = []
    try:
        reader = csv.DictReader(io.StringIO(text, newline=""))
        names = reader.fieldnames or []
        if len(set(names)) != len(names):
            raise InputError("%s file has a repeated column name" % label)
        missing = [name for name in columns if name not in names]
        if missing:
            raise InputError("%s file is missing column %s" % (label, missing[0]))
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise InputError("%s line %d: wrong number of fields" % (label, reader.line_num))
            if len(rows) >= max_rows:
                raise InputError("%s file has more than %d rows" % (label, max_rows))
            item = {key: value.strip() for key, value in row.items()}
            item["_line"] = str(reader.line_num)
            rows.append(item)
    except csv.Error:
        raise InputError("%s file is not valid CSV" % label)
    return rows


def load_tasks(data: bytes) -> List[Task]:
    tasks: List[Task] = []
    seen: Set[str] = set()
    for row in read_rows("tasks", data, TASK_COLUMNS, MAX_TASKS):
        where = "tasks line %s" % row["_line"]

        def date_of(column: str) -> Optional[datetime.date]:
            return parse_date(row[column], "%s: %s" % (where, column)) if row[column] else None

        def int_of(column: str, low: int, high: int) -> Optional[int]:
            return parse_int(row[column], "%s: %s" % (where, column), low, high) if row[column] else None

        if not ID_PATTERN.match(row["id"]):
            raise InputError("%s: id must be 1 to 40 letters, digits, dot, dash or underscore" % where)
        if row["id"] in seen:
            raise InputError("%s: repeated id %s" % (where, row["id"]))
        seen.add(row["id"])
        if row["type"] not in TASK_TYPES:
            raise InputError("%s: type must be one of %s" % (where, "/".join(TASK_TYPES)))
        if row["constraint"] not in CONSTRAINTS:
            raise InputError("%s: constraint must be empty or one of %s" % (where, "/".join(CONSTRAINTS[1:])))
        pct = parse_int(row["pct_complete"], "%s: pct_complete" % where, 0, 100)
        task = Task(
            row["id"], row["type"], int_of("duration_wd", 0, 99999), pct,
            date_of("baseline_start"), date_of("baseline_finish"), date_of("forecast_start"),
            date_of("forecast_finish"), date_of("actual_start"), date_of("actual_finish"),
            int_of("total_float_wd", -99999, 99999), row["constraint"], row["justification"],
        )
        if task.type == "task" and not task.complete and (task.duration is None or task.total_float is None):
            raise InputError("%s: duration_wd and total_float_wd are required for an incomplete task" % where)
        tasks.append(task)
    return tasks


def load_links(data: bytes, task_ids: Set[str]) -> List[Link]:
    links: List[Link] = []
    seen: Set[tuple] = set()
    for row in read_rows("links", data, LINK_COLUMNS, MAX_LINKS):
        where = "links line %s" % row["_line"]
        for column in ("pred", "succ"):
            if row[column] not in task_ids:
                raise InputError("%s: %s %s is not a task id" % (where, column, row[column] or "(empty)"))
        if row["pred"] == row["succ"]:
            raise InputError("%s: a task cannot link to itself" % where)
        if row["type"] not in LINK_TYPES:
            raise InputError("%s: type must be one of %s" % (where, "/".join(LINK_TYPES)))
        if (row["pred"], row["succ"]) in seen:
            raise InputError("%s: repeated link %s -> %s" % (where, row["pred"], row["succ"]))
        seen.add((row["pred"], row["succ"]))
        links.append(Link(row["pred"], row["succ"], row["type"], parse_int(row["lag_wd"], "%s: lag_wd" % where, -9999, 9999)))
    return links
