import io
import json
import os
import sys
import unittest
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True

from schedule_logic_check import cli, model  # noqa: E402

SAMPLES = os.path.join(ROOT, "samples")
STATUS = ["--status-date", "2026-12-01"]
LINKS_HEADER = "pred,succ,type,lag_wd"


def row(task_id: str, kind: str = "task", dur: str = "10", pct: str = "0", bf: str = "2027-01-15", fs: str = "2026-12-10",
        ff: str = "2027-01-15", as_: str = "", af: str = "", flt: str = "0", con: str = "", just: str = "", bs: str = "2026-12-10") -> str:
    return ",".join([task_id, "Task " + task_id, kind, dur, pct, bs, bf, fs, ff, as_, af, flt, con, just])


TASKS_HEADER = "id,name,type,duration_wd,pct_complete,baseline_start,baseline_finish,forecast_start,forecast_finish,actual_start,actual_finish,total_float_wd,constraint,justification"


def run(task_rows: List[str], link_rows: List[str], extra: Optional[List[str]] = None) -> Tuple[int, str, str]:
    """Run the CLI in-process on in-memory CSV text; nothing is read from or written to disk."""
    files: Dict[str, bytes] = {
        "t.csv": ("\n".join([TASKS_HEADER] + task_rows) + "\n").encode("utf-8"),
        "l.csv": ("\n".join([LINKS_HEADER] + link_rows) + "\n").encode("utf-8"),
    }
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(["--tasks", "t.csv", "--links", "l.csv"] + STATUS + (extra or []), out, err, lambda path: files[path])
    return code, out.getvalue(), err.getvalue()


def lines_of(out: str, check: str) -> List[str]:
    return [line for line in out.splitlines() if line.startswith(check + " ") or line.startswith(check + ":")]


def metric_line(out: str, name: str) -> str:
    return [line for line in out.splitlines() if line.startswith("metric %s |" % name)][0]


CLEAN_TASKS = [row("A", dur="5", flt="1"), row("B", dur="5", flt="2"), row("C", dur="5", flt="3")]
CLEAN_LINKS = ["S,A,FS,0", "A,B,FS,0", "B,C,FS,0", "C,F,FS,0"]
START_FINISH = [row("S", "milestone", dur="0"), row("F", "milestone", dur="0")]


class ScheduleLogicCheckTest(unittest.TestCase):
    def test_clean_homebuilding_schedule_exits_0_with_all_metrics_in_range(self) -> None:
        with open(os.path.join(SAMPLES, "tasks_clean.csv"), "rb") as tasks, open(os.path.join(SAMPLES, "links_clean.csv"), "rb") as links:
            files = {"t": tasks.read(), "l": links.read()}
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(["--tasks", "t", "--links", "l"] + STATUS + ["--detail-window-end", "2027-01-31"], out, err, lambda path: files[path])
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), "")
        self.assertIn("no findings", out.getvalue())
        self.assertEqual(sum(1 for line in out.getvalue().splitlines() if line.startswith("metric ") and line.endswith("| ok")), 9)

    def test_gao_driveway_ff_pattern_gives_dangling_start(self) -> None:
        tasks = [row("G", dur="4"), row("D", dur="4"), row("FG", dur="4"), row("L", dur="4")] + START_FINISH
        links = ["S,G,FS,0", "G,D,FS,0", "D,FG,FF,0", "FG,L,FS,0", "L,F,FS,0"]
        code, out, _ = run(tasks, links)
        self.assertEqual(lines_of(out, "dangling-start"), ["dangling-start FG: warning: every predecessor link is FF or SF, so no link drives its start (GAO-16-89G BP2)"])
        self.assertEqual(code, 0)

    def test_ss_only_successor_gives_dangling_finish(self) -> None:
        code, out, _ = run(CLEAN_TASKS + START_FINISH, ["S,A,FS,0", "A,B,SS,0", "A,C,SS,0", "B,C,FS,0", "C,F,FS,0"])
        self.assertEqual([line.split(":")[0] for line in lines_of(out, "dangling-finish")], ["dangling-finish A"])
        self.assertEqual(code, 0)

    def test_three_task_cycle_exits_1_with_circular(self) -> None:
        code, out, _ = run(CLEAN_TASKS + START_FINISH, ["S,A,FS,0", "A,B,FS,0", "B,C,FS,0", "C,A,FS,0", "C,F,FS,0"])
        self.assertEqual(code, 1)
        self.assertEqual(lines_of(out, "circular"), ["circular A: error: tasks A, B, C form a loop, for example A -> B -> C -> A (GAO-16-89G BP2)"])

    def test_fs_triangle_gives_redundant(self) -> None:
        code, out, _ = run(CLEAN_TASKS + START_FINISH, CLEAN_LINKS + ["A,C,FS,0"])
        self.assertEqual(lines_of(out, "redundant"), ["redundant A->C: warning: FS link is redundant: the FS path A -> B -> C already exists (GAO-16-89G BP2)"])
        self.assertEqual(code, 0)
        _, out2, _ = run(CLEAN_TASKS + START_FINISH, CLEAN_LINKS + ["A,C,SS,0"])
        self.assertEqual(lines_of(out2, "redundant"), [])

    def test_unjustified_open_end_is_reported_and_a_justified_one_is_not(self) -> None:
        tasks = CLEAN_TASKS + START_FINISH + [row("X"), row("Y", just="Owner supplied; nothing follows")]
        _, out, _ = run(tasks, CLEAN_LINKS + ["A,X,FS,0", "A,Y,FS,0"])
        self.assertEqual(lines_of(out, "open-end"), ["open-end X: warning: no successor and no justification (GAO-16-89G BP2)"])

    def test_mso_constraint_counts_and_snet_does_not(self) -> None:
        tasks = [row("A", con="MSO"), row("B", con="SNET"), row("C", con="ASAP")] + START_FINISH
        _, out, _ = run(tasks, CLEAN_LINKS)
        self.assertIn("1 of 3 (33.3%)", metric_line(out, "hard-constraints"))
        self.assertIn("; items: A", lines_of(out, "dcma-metrics hard-constraints")[0])

    def test_negative_lag_counts_as_lead(self) -> None:
        _, out, _ = run(CLEAN_TASKS + START_FINISH, ["S,A,FS,0", "A,B,FS,-2", "B,C,FS,0", "C,F,FS,0"])
        self.assertIn("1 of 3 (33.3%)", metric_line(out, "leads"))
        self.assertIn("; items: A->B", lines_of(out, "dcma-metrics leads")[0])
        self.assertIn("0 of 3 (0.0%)", metric_line(out, "lags"))

    def test_lag_share_above_five_percent_warns_and_exactly_five_does_not(self) -> None:
        tasks = [row("T%d" % n) for n in range(20)] + START_FINISH
        links = ["S,T0,FS,0", "T19,F,FS,0"] + ["T%d,T%d,FS,0" % (n, n + 1) for n in range(19)]
        _, out, _ = run(tasks, links)
        self.assertEqual(lines_of(out, "dcma-metrics lags"), [])
        links[2] = "T0,T1,FS,2"
        _, out2, _ = run(tasks, links)
        self.assertEqual(metric_line(out2, "lags").split(" | ")[3:], ["1 of 20 (5.0%)", "max 5%", "ok"])
        links[3] = "T1,T2,FS,3"
        _, out3, _ = run(tasks, links)
        self.assertEqual(metric_line(out3, "lags").split(" | ")[3:], ["2 of 20 (10.0%)", "max 5%", "above"])

    def test_float_45_is_high_and_44_is_not(self) -> None:
        _, out, _ = run([row("A", flt="45"), row("B", flt="44"), row("C", flt="1")] + START_FINISH, CLEAN_LINKS)
        self.assertIn("1 of 3 (33.3%)", metric_line(out, "high-float"))
        self.assertIn("; items: A", lines_of(out, "dcma-metrics high-float")[0])
        self.assertEqual(lines_of(out, "dcma-metrics negative-float"), [])

    def test_forecast_before_status_date_gives_invalid_dates(self) -> None:
        tasks = [row("A", fs="2026-11-20"), row("B", fs="2026-11-20", as_="2026-11-20", ff="2026-11-25"), row("C")] + START_FINISH
        code, out, _ = run(tasks, CLEAN_LINKS)
        self.assertEqual(code, 1)
        self.assertEqual(lines_of(out, "invalid-dates"), [
            "invalid-dates A: error: forecast start 2026-11-20 is before the status date and the task has not started (PAM 200.1 §4.9)",
            "invalid-dates B: error: forecast finish 2026-11-25 is before the status date and the task is not complete (PAM 200.1 §4.9)",
        ])

    def test_actual_dates_after_status_date_and_finish_without_start_are_errors(self) -> None:
        tasks = [row("A", as_="2026-12-02", pct="10"), row("B", pct="100", af="2026-11-20"), row("C", pct="100", as_="2026-11-01", af="2026-12-03")] + START_FINISH
        code, out, _ = run(tasks, CLEAN_LINKS)
        self.assertEqual(code, 1)
        messages = [line.split(": ", 2)[2] for line in lines_of(out, "invalid-dates")]
        self.assertEqual(messages, [
            "actual start 2026-12-02 is after the status date (PAM 200.1 §4.9)",
            "actual finish without an actual start (PAM 200.1 §4.9)",
            "actual finish 2026-12-03 is after the status date (PAM 200.1 §4.9)",
        ])

    def test_completed_loe_summary_and_milestone_rows_are_excluded_from_percentages(self) -> None:
        tasks = [row("A", pct="100", af="2026-11-20", as_="2026-11-10", con="MSO"), row("B", pct="40", con="MSO"), row("C", pct="0"), row("D", pct="0"),
                 row("L", "loe", con="MSO"), row("U", "summary", con="MSO"), row("M", "milestone", con="MSO"), row("Z", pct="0", af="", as_="")]
        links = ["A,B,FS,0", "B,C,FS,0", "C,D,FS,0", "D,Z,FS,0", "Z,L,FS,0", "L,U,FS,0", "U,M,FS,0"]
        _, out, _ = run(tasks, links)
        self.assertIn("population incomplete-tasks=4 excluded: completed=1 loe=1 summary=1 milestone=1", out)
        self.assertIn("1 of 4 (25.0%)", metric_line(out, "hard-constraints"))
        self.assertIn("population links=7 counted=4 ", out)

    def test_bei_on_ten_task_sample_matches_hand_computed_value(self) -> None:
        # Baseline count: T1-T6 (finish on or before 2026-12-01) plus T7 (no baseline finish) = 7. Completed: T1-T5 = 5. 5 / 7 = 0.714..., printed 0.71.
        done = dict(pct="100", as_="2026-10-01", af="2026-11-15", bf="2026-11-20")
        tasks = [row("T%d" % n, **done) for n in range(1, 6)]
        tasks += [row("T6", bf="2026-12-01"), row("T7", bf=""), row("T8", bf="2026-12-02"), row("T9", bf="2027-01-05"), row("T10", bf="2027-01-06")] + START_FINISH
        links = ["S,T1,FS,0", "T10,F,FS,0"] + ["T%d,T%d,FS,0" % (n, n + 1) for n in range(1, 10)]
        # the Ticket-sized sample has an empty baseline_finish cell, which is allowed
        code, out, _ = run(tasks, links)
        self.assertEqual(code, 0)
        self.assertEqual(metric_line(out, "bei").split(" | ")[3:], ["0.71 (5 completed / 7 baseline count)", "min 0.95", "below"])
        self.assertEqual(lines_of(out, "dcma-metrics bei"), ["dcma-metrics bei: warning: BEI 0.71 (5 completed / 7 baseline count) is under 0.95 (PAM 200.1 §3.1.2.4)"])

    def test_sf_link_is_listed_individually(self) -> None:
        _, out, _ = run(CLEAN_TASKS + START_FINISH, ["S,A,FS,0", "A,B,FS,0", "B,C,SF,0", "C,F,FS,0", "A,C,FS,0"])
        self.assertEqual(lines_of(out, "dcma-metrics B->C"), ["dcma-metrics B->C: warning: SF link: the pamphlet says SF may be used only very rarely and with detailed justification (PAM 200.1 §4.4)"])
        self.assertIn("below", metric_line(out, "relationship-types"))

    def test_high_duration_is_not_computed_without_a_detail_window(self) -> None:
        tasks = [row("A", dur="45", bs="2026-12-10"), row("B", dur="44", bs="2026-12-10"), row("C", dur="60", bs="2027-06-01")] + START_FINISH
        _, out, _ = run(tasks, CLEAN_LINKS)
        self.assertEqual(metric_line(out, "high-duration").split(" | ")[3:], ["not computed", "needs --detail-window-end", "not computed"])
        _, out2, _ = run(tasks, CLEAN_LINKS, ["--detail-window-end", "2027-01-31"])
        self.assertIn("1 of 3 (33.3%)", metric_line(out2, "high-duration"))
        self.assertIn("; items: A", lines_of(out2, "dcma-metrics high-duration")[0])

    def test_malformed_csv_exits_2(self) -> None:
        for bad_tasks, message in [
            ([row("A", pct="forty")], "error: tasks line 2: pct_complete must be a whole number from 0 to 100\n"),
            ([row("A"), row("A")], "error: tasks line 3: repeated id A\n"),
            ([row("A", fs="2026-13-40")], "error: tasks line 2: forecast_start is not a real date\n"),
            ([row("A", kind="epic")], "error: tasks line 2: type must be one of task/milestone/summary/loe\n"),
            ([row("A", flt="")], "error: tasks line 2: duration_wd and total_float_wd are required for an incomplete task\n"),
            (["A,only,three"], "error: tasks line 2: wrong number of fields\n"),
        ]:
            code, out, err = run(bad_tasks, [])
            self.assertEqual((code, out, err), (2, "", message))
        files = {"t": b"id,name\nA,x\n", "l": b""}
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(cli.main(["--tasks", "t", "--links", "l"] + STATUS, out, err, lambda path: files[path]), 2)
        self.assertEqual((out.getvalue(), err.getvalue()), ("", "error: tasks file is missing column type\n"))
        files = {"t": b"\xff\xfe", "l": b""}
        err = io.StringIO()
        self.assertEqual(cli.main(["--tasks", "t", "--links", "l"] + STATUS, io.StringIO(), err, lambda path: files[path]), 2)
        self.assertEqual(err.getvalue(), "error: tasks file is not UTF-8\n")

    def test_bad_links_exit_2(self) -> None:
        for link_rows, message in [
            (["A,Q,FS,0"], "error: links line 2: succ Q is not a task id\n"),
            (["A,A,FS,0"], "error: links line 2: a task cannot link to itself\n"),
            (["A,B,XX,0"], "error: links line 2: type must be one of FS/SS/FF/SF\n"),
            (["A,B,FS,0", "A,B,SS,1"], "error: links line 3: repeated link A -> B\n"),
            (["A,B,FS,x"], "error: links line 2: lag_wd must be a whole number from -9999 to 9999\n"),
        ]:
            code, out, err = run(CLEAN_TASKS, link_rows)
            self.assertEqual((code, out, err), (2, "", message))

    def test_bad_arguments_exit_2_with_empty_stdout(self) -> None:
        usage = "error: expected --tasks FILE --links FILE --status-date YYYY-MM-DD [--detail-window-end YYYY-MM-DD] [--json]\n"
        for argv in ([], ["--tasks", "t.csv"], ["--tasks", "t.csv", "--links", "l.csv"], ["--tasks", "t.csv", "--links", "l.csv"] + STATUS + ["--bogus"],
                     ["--tasks", "t.csv", "--tasks", "t.csv", "--links", "l.csv"] + STATUS, ["--tasks"]):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(cli.main(argv, out, err, lambda path: b""), 2)
            self.assertEqual((out.getvalue(), err.getvalue()), ("", usage))
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(cli.main(["--tasks", "t", "--links", "l", "--status-date", "12/01/2026"], out, err, lambda path: b""), 2)
        self.assertEqual((out.getvalue(), err.getvalue()), ("", "error: --status-date must be a date like 2026-12-01\n"))

    def test_json_output_has_findings_metrics_and_summary(self) -> None:
        code, out, _ = run(CLEAN_TASKS + START_FINISH, ["S,A,FS,0", "A,B,FS,0", "B,C,FS,0", "C,A,FS,0", "C,F,FS,0"], ["--json"])
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(sorted(data), ["findings", "metrics", "population", "summary"])
        self.assertEqual(data["findings"][-1]["check"], "circular")
        self.assertEqual(data["summary"], {"rows": 5, "links": 5, "errors": 1, "warnings": 0})
        self.assertEqual(sorted(data["metrics"][0]), ["limit", "name", "population", "section", "status", "value"])

    def test_committed_samples_give_the_documented_exit_codes(self) -> None:
        def sample(tasks_name: str, links_name: str) -> Tuple[int, str, str]:
            out, err = io.StringIO(), io.StringIO()
            code = cli.main(["--tasks", os.path.join(SAMPLES, tasks_name), "--links", os.path.join(SAMPLES, links_name)] + STATUS + ["--detail-window-end", "2027-01-31"], out, err)
            return code, out.getvalue(), err.getvalue()
        self.assertEqual(sample("tasks_clean.csv", "links_clean.csv")[0], 0)
        code, out, _ = sample("tasks_broken.csv", "links_broken.csv")
        self.assertEqual(code, 1)
        for check in ("dcma-metrics", "invalid-dates", "open-end", "dangling-start", "dangling-finish", "circular", "redundant"):
            self.assertTrue(lines_of(out, check), check)
        self.assertEqual(sample("tasks_malformed.csv", "links_clean.csv")[::2], (2, "error: tasks line 6: pct_complete must be a whole number from 0 to 100\n"))
        self.assertEqual(model.MAX_BYTES, 1048576)


if __name__ == "__main__":
    unittest.main()
