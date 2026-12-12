"""Check hand-calculated timing, trace pairing, and the saved experiment outputs."""

import argparse
import csv
import gzip
import json
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from model import NS_PER_US, TIERS, Request, Tier, generate_workload, metrics, replay, schedule


ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config" / "experiment.json").read_text(encoding="utf-8"))


class ModelChecks(unittest.TestCase):
    def test_fifo_serialization_and_propagation(self):
        requests = [
            Request(0, 0, 0, 0, "remote", "read", 20),
            Request(1, 0, 0, 0, "remote", "read", 20),
            Request(0, 0, 0, 0, "hbm", "write", 20),
            Request(0, 1, 0, 40, "remote", "read", 20),
        ]
        tiers = {"hbm": Tier(20, 1), "remote": Tier(2, 7)}
        timings = list(replay(zip((0, 0, 0, 40), requests), tiers))
        self.assertEqual(
            [(t.start_ns, t.transfer_end_ns, t.completion_ns, t.waiting_requests)
             for t in timings],
            [(0, 10, 17, 0), (10, 20, 27, 1), (0, 1, 2, 0), (40, 50, 57, 0)],
        )
        summary = metrics(timings, "remote", 45, 5)
        self.assertEqual(summary["read_bytes"], 60)
        self.assertEqual(summary["uncompleted_bytes"], 20)
        self.assertEqual(summary["prefix_reread_bytes"], 20)
        self.assertEqual(summary["outstanding_peak_requests"], 2)
        self.assertAlmostEqual(summary["busy_percent"], 100 * 25 / 45)
        self.assertAlmostEqual(summary["drain_us"], 0.012)
        self.assertAlmostEqual(summary["p99_us"], 0.027)

    def test_identical_demands_and_fixed_observation_window(self):
        work = CONFIG["workload"]
        exp = CONFIG["experiment"]
        count, seed = 16, exp["seeds"][0]
        workload = generate_workload(work, count, seed)
        horizon = work["rounds"] * work["period_us"] * NS_PER_US
        for width in (exp["aligned_us"], exp["staggered_us"]):
            arrivals = schedule(workload, count, seed, width, work["period_us"])
            self.assertEqual(Counter(r for _, r in arrivals), Counter(workload))
            self.assertTrue(all(0 <= time < horizon for time, _ in arrivals))
            shifts = defaultdict(set)
            for time, request in arrivals:
                shifts[request.session].add(time - request.offset_ns)
            self.assertTrue(all(len(values) == 1 for values in shifts.values()))


def verify_output(output):
    config = json.loads((output / "config.json").read_text(encoding="utf-8"))
    exp = config["experiment"]
    with (output / "runs.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    grouped = defaultdict(dict)
    for row in rows:
        key = tuple(row[field] for field in ("seed", "sessions", "remote_gb_s", "tier"))
        assert row["case"] not in grouped[key], (key, row["case"])
        grouped[key][row["case"]] = row
        assert 0 <= float(row["busy_percent"]) <= 100, row
        assert 0 <= int(row["prefix_reread_bytes"]) <= int(row["read_bytes"]), row
        assert int(row["queue_peak_requests"]) <= int(row["outstanding_peak_requests"]), row
        assert float(row["p50_us"]) <= float(row["p95_us"]) <= float(row["p99_us"]), row
    expected = len(exp["seeds"]) * len(exp["sessions"]) * len(exp["remote_gb_s"]) * len(TIERS)
    assert len(grouped) == expected
    for key, cases in grouped.items():
        expected_cases = {"aligned", "staggered"}
        if (int(key[1]), int(key[2])) == (exp["reference_sessions"], exp["phase_sweep_remote_gb_s"]):
            expected_cases.update(f"phase_{width}" for width in exp["intermediate_us"])
        assert cases.keys() == expected_cases, (key, cases.keys())
        baseline = cases["staggered"]
        for row in cases.values():
            for field in ("requests", "read_bytes", "write_bytes", "prefix_reread_bytes",
                          "offered_gb_s"):
                assert row[field] == baseline[field], (key, row["case"], field)
            if key[1] == "1":
                assert row["p99_us"] == baseline["p99_us"], (key, row["case"])
    seed = exp["seeds"][0]
    count, bandwidth = exp["reference_sessions"], exp["phase_sweep_remote_gb_s"]
    paired = []
    for case in ("aligned", "staggered"):
        sizes, count_by_tier = Counter(), Counter()
        latencies = defaultdict(list)
        session_origin = {}
        signature = Counter()
        transfer_end = defaultdict(int)
        with gzip.open(output / f"reference_{case}.csv.gz", "rt", newline="") as handle:
            for row in csv.DictReader(handle):
                arrival, start, end, completion = (
                    int(row[field]) for field in
                    ("arrival_ns", "service_start_ns", "transfer_end_ns", "completion_ns")
                )
                assert arrival <= start < end <= completion
                tier = row["tier"]
                assert start == max(arrival, transfer_end[tier])
                transfer_end[tier] = end
                sizes[tier, row["operation"]] += int(row["size_bytes"])
                count_by_tier[tier] += 1
                latencies[tier].append(completion - arrival)
                relative = arrival - session_origin.setdefault(row["session"], arrival)
                fields = ("session", "turn", "token", "tier", "operation", "size_bytes")
                signature[tuple(row[field] for field in fields) + (relative,)] += 1
        paired.append(signature)
        for tier in TIERS:
            summary = grouped[(str(seed), str(count), str(bandwidth), tier)][case]
            assert count_by_tier[tier] == int(summary["requests"])
            for op in ("read", "write"):
                assert sizes[tier, op] == int(summary[f"{op}_bytes"])
            ordered = sorted(latencies[tier])
            for percent in (50, 95, 99):
                rank = (percent * len(ordered) + 99) // 100
                assert ordered[rank - 1] / NS_PER_US == float(summary[f"p{percent}_us"])
    assert paired[0] == paired[1], "The paired traces differ beyond each session's phase"
    print(f"Verified {expected} pairs and both request-level logs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path)
    arguments = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ModelChecks)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if arguments.results:
        verify_output(arguments.results)
