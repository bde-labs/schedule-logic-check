"""The checks: DCMA PAM 200.1 metrics, invalid dates, and GAO-16-89G logic findings."""

import datetime
from typing import Dict, List, NamedTuple, Optional

from . import graph, model

SEVERITIES = ("error", "warning")
HIGH_WD = 44
PAM = "PAM 200.1 "
GAO = "GAO-16-89G BP2"


class Finding(NamedTuple):
    check: str
    subject: str
    severity: str
    message: str


class Metric(NamedTuple):
    name: str
    section: str
    population: str
    value: str
    limit: str
    status: str


class Options(NamedTuple):
    status_date: datetime.date
    window_end: Optional[datetime.date]


class Report(NamedTuple):
    population: List[str]
    metrics: List[Metric]
    findings: List[Finding]
    rows: int
    links: int


def pct_text(num: int, den: int) -> str:
    if den == 0:
        return "n/a"
    return "%d.%d%%" % divmod((2000 * num + den) // (2 * den), 10)


def ratio_text(num: int, den: int) -> str:
    return "%d.%02d" % divmod((200 * num + den) // (2 * den), 100)


def tail(items: List[str]) -> str:
    return "; items: " + ", ".join(items) if items else ""


def split_population(tasks: List[model.Task]) -> Dict[str, List[model.Task]]:
    groups: Dict[str, List[model.Task]] = {"loe": [], "summary": [], "milestone": [], "completed": [], "population": []}
    for task in tasks:
        if task.type in ("loe", "summary", "milestone"):
            groups[task.type].append(task)
        elif task.complete:
            groups["completed"].append(task)
        else:
            groups["population"].append(task)
    return groups


def share_metric(name: str, section: str, noun: str, items: List[str], den: int, limit: Optional[int], desc: str,
                 metrics: List[Metric], findings: List[Finding]) -> None:
    """A count metric: above `limit` percent (or above zero when limit is None) is a warning."""
    num = len(items)
    above = num > 0 if limit is None else num * 100 > limit * den
    value = "%d of %d (%s)" % (num, den, pct_text(num, den))
    shown = "goal %d" % 0 if limit is None else "max %d%%" % limit
    metrics.append(Metric(name, PAM + section, noun, value, shown, "above" if above else "ok"))
    if above:
        findings.append(Finding("dcma-metrics", name, "warning", "%s: %s, over the limit (%s, %s)%s" % (desc, value, shown, PAM + section, tail(items))))


def check_all(tasks: List[model.Task], links: List[model.Link], opts: Options) -> Report:
    groups = split_population(tasks)
    pop = groups["population"]
    pop_ids = {task.id for task in pop}
    ids = [task.id for task in tasks]
    by_id = {task.id: task for task in tasks}
    preds: Dict[str, List[model.Link]] = {task_id: [] for task_id in ids}
    succs: Dict[str, List[model.Link]] = {task_id: [] for task_id in ids}
    for link in links:
        succs[link.pred].append(link)
        preds[link.succ].append(link)
    counted = [link for link in links if link.succ in pop_ids]
    metrics: List[Metric] = []
    findings: List[Finding] = []
    population = [
        "population incomplete-tasks=%d excluded: completed=%d loe=%d summary=%d milestone=%d" % (
            len(pop), len(groups["completed"]), len(groups["loe"]), len(groups["summary"]), len(groups["milestone"])),
        "population links=%d counted=%d (successor is in the incomplete-task population)" % (len(links), len(counted)),
    ]
    label = "incomplete tasks"
    link_label = "links into incomplete tasks"
    share_metric("missing-logic", "§4.1", label, [t.id for t in pop if not preds[t.id] or not succs[t.id]], len(pop), 5,
                 "incomplete tasks missing a predecessor or a successor", metrics, findings)
    share_metric("leads", "§4.2", link_label, ["%s->%s" % (l.pred, l.succ) for l in counted if l.lag < 0], len(counted), None,
                 "links with a lead (negative lag)", metrics, findings)
    share_metric("lags", "§4.3", link_label, ["%s->%s" % (l.pred, l.succ) for l in counted if l.lag > 0], len(counted), 5,
                 "links with a lag", metrics, findings)
    fs_count = sum(1 for l in counted if l.type == "FS")
    fs_below = fs_count * 100 < 90 * len(counted)
    metrics.append(Metric("relationship-types", PAM + "§4.4", link_label, "%d of %d (%s) FS" % (fs_count, len(counted), pct_text(fs_count, len(counted))),
                          "min 90%", "below" if fs_below else "ok"))
    if fs_below:
        findings.append(Finding("dcma-metrics", "relationship-types", "warning", "finish-to-start links: %d of %d (%s), under the limit (min 90%%, %s)" % (
            fs_count, len(counted), pct_text(fs_count, len(counted)), PAM + "§4.4")))
    for link in counted:
        if link.type == "SF":
            findings.append(Finding("dcma-metrics", "%s->%s" % (link.pred, link.succ), "warning",
                                    "SF link: the pamphlet says SF may be used only very rarely and with detailed justification (%s§4.4)" % PAM))
    share_metric("hard-constraints", "§4.5", label, [t.id for t in pop if t.constraint in model.HARD_CONSTRAINTS], len(pop), 5,
                 "incomplete tasks with a hard constraint (MSO, MFO, SNLT, FNLT)", metrics, findings)
    share_metric("high-float", "§4.6", label, [t.id for t in pop if (t.total_float or 0) > HIGH_WD], len(pop), 5,
                 "incomplete tasks with total float over %d working days" % HIGH_WD, metrics, findings)
    share_metric("negative-float", "§4.7", label, [t.id for t in pop if (t.total_float or 0) < 0], len(pop), None,
                 "incomplete tasks with negative total float", metrics, findings)
    if opts.window_end is None:
        metrics.append(Metric("high-duration", PAM + "§4.8", label, "not computed", "needs --detail-window-end", "not computed"))
    else:
        share_metric("high-duration", "§4.8", label, [t.id for t in pop if (t.duration or 0) > HIGH_WD and t.baseline_start is not None and t.baseline_start <= opts.window_end],
                     len(pop), 5, "incomplete tasks with duration over %d working days starting in the detail window" % HIGH_WD, metrics, findings)
    # BEI (PAM 200.1 section 3.1.2.4): tasks completed / baseline count, as the prose and the numbered steps say.
    task_rows = [t for t in tasks if t.type == "task"]
    baseline_count = sum(1 for t in task_rows if t.baseline_finish is None or t.baseline_finish <= opts.status_date)
    done = sum(1 for t in task_rows if t.complete)
    bei_below = done * 100 < 95 * baseline_count
    metrics.append(Metric("bei", PAM + "§3.1.2.4", "tasks of type task, completed included",
                          "%s (%d completed / %d baseline count)" % (ratio_text(done, baseline_count) if baseline_count else "n/a", done, baseline_count),
                          "min 0.95", "below" if bei_below else "ok"))
    if bei_below:
        findings.append(Finding("dcma-metrics", "bei", "warning", "BEI %s (%d completed / %d baseline count) is under 0.95 (%s§3.1.2.4)" % (
            ratio_text(done, baseline_count), done, baseline_count, PAM)))
    findings.extend(invalid_dates(tasks, opts.status_date))
    findings.extend(logic_findings(tasks, links, preds, succs))
    return Report(population, metrics, findings, len(tasks), len(links))


def invalid_dates(tasks: List[model.Task], status: datetime.date) -> List[Finding]:
    found: List[Finding] = []
    for task in tasks:
        active = task.type in ("task", "milestone") and not task.complete
        if active and task.forecast_start is not None and task.actual_start is None and task.forecast_start < status:
            found.append(Finding("invalid-dates", task.id, "error", "forecast start %s is before the status date and the task has not started (%s§4.9)" % (task.forecast_start, PAM)))
        if active and task.forecast_finish is not None and task.forecast_finish < status:
            found.append(Finding("invalid-dates", task.id, "error", "forecast finish %s is before the status date and the task is not complete (%s§4.9)" % (task.forecast_finish, PAM)))
        if task.actual_start is not None and task.actual_start > status:
            found.append(Finding("invalid-dates", task.id, "error", "actual start %s is after the status date (%s§4.9)" % (task.actual_start, PAM)))
        if task.actual_finish is not None and task.actual_finish > status:
            found.append(Finding("invalid-dates", task.id, "error", "actual finish %s is after the status date (%s§4.9)" % (task.actual_finish, PAM)))
        if task.actual_finish is not None and task.actual_start is None:
            found.append(Finding("invalid-dates", task.id, "error", "actual finish without an actual start (%s§4.9)" % PAM))
    return found


def logic_findings(tasks: List[model.Task], links: List[model.Link], preds: Dict[str, List[model.Link]],
                   succs: Dict[str, List[model.Link]]) -> List[Finding]:
    found: List[Finding] = []
    active = [t for t in tasks if t.type in ("task", "milestone") and not t.complete]
    # The start and finish milestones are the exceptions: a milestone is exempt only when it is the one milestone lacking that link.
    no_pred = [t for t in active if not preds[t.id] and t.type == "milestone"]
    no_succ = [t for t in active if not succs[t.id] and t.type == "milestone"]
    start_ok = no_pred[0].id if len(no_pred) == 1 else ""
    finish_ok = no_succ[0].id if len(no_succ) == 1 else ""
    for task in active:
        missing = []
        if not preds[task.id] and task.id != start_ok:
            missing.append("predecessor")
        if not succs[task.id] and task.id != finish_ok:
            missing.append("successor")
        if missing and not task.justification:
            found.append(Finding("open-end", task.id, "warning", "no %s and no justification (%s)" % (" and no ".join(missing), GAO)))
    for task in active:
        if preds[task.id] and all(l.type in ("FF", "SF") for l in preds[task.id]):
            found.append(Finding("dangling-start", task.id, "warning", "every predecessor link is FF or SF, so no link drives its start (%s)" % GAO))
    for task in active:
        if succs[task.id] and all(l.type == "SS" for l in succs[task.id]):
            found.append(Finding("dangling-finish", task.id, "warning", "every successor link is SS, so its finish drives nothing (%s)" % GAO))
    ids = [t.id for t in tasks]
    for group in graph.loops(ids, links):
        cycle = graph.loop_example(group, links)
        found.append(Finding("circular", group[0], "error", "tasks %s form a loop, for example %s (%s)" % (", ".join(group), " -> ".join(cycle), GAO)))
    for path in graph.redundant_links(ids, links):
        found.append(Finding("redundant", "%s->%s" % (path[0], path[-1]), "warning",
                             "FS link is redundant: the FS path %s already exists (%s)" % (" -> ".join(path), GAO)))
    return found
