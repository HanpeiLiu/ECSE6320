"""Run the paired experiment and save reproducible data."""

import argparse
import csv
import gzip
import io
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from model import NS_PER_US, TIERS, Tier, generate_workload, metrics, replay, schedule


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_replay(path, timings):
    fields = (
        "session", "turn", "token", "tier", "operation", "size_bytes",
        "arrival_ns", "service_start_ns", "transfer_end_ns", "completion_ns",
        "waiting_requests",
    )
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(fields)
            for record in timings:
                req = record.request
                writer.writerow((
                    req.session, req.turn, req.token, req.tier, req.operation, req.size_bytes,
                    record.arrival_ns, record.start_ns, record.transfer_end_ns,
                    record.completion_ns, record.waiting_requests,
                ))


def queue_timeline(timings, case, start_ns, end_ns):
    rows = []
    for tier in TIERS:
        events = Counter()
        for record in timings:
            if record.request.tier == tier and record.start_ns > record.arrival_ns:
                events[record.arrival_ns] += 1
                events[record.start_ns] -= 1
        waiting = 0
        for time in sorted({*events, start_ns, end_ns}):
            waiting += events[time]
            if start_ns <= time <= end_ns:
                rows.append({
                    "case": case,
                    "tier": tier,
                    "time_us": (time - start_ns) / NS_PER_US,
                    "waiting_requests": waiting,
                })
    return rows


def run_experiment(config, output):
    work = config["workload"]
    memory = config["memory"]
    exp = config["experiment"]
    period = work["period_us"] * NS_PER_US
    horizon = work["rounds"] * period
    bin_ns = exp["arrival_bin_us"] * NS_PER_US
    reference_sessions = exp["reference_sessions"]
    reference_bandwidth = exp["phase_sweep_remote_gb_s"]
    reference_seed = exp["seeds"][0]
    start = exp["timeline_round"] * period
    if not (0 <= start < horizon and bin_ns > 0 and horizon % bin_ns == 0):
        raise ValueError("Timeline round must exist and arrival bins must divide the horizon")
    if reference_sessions not in exp["sessions"] or reference_bandwidth not in exp["remote_gb_s"]:
        raise ValueError("The phase sweep reference must be included in the main sweep")

    summaries = []
    timelines = []
    for seed in exp["seeds"]:
        for count in exp["sessions"]:
            workload = generate_workload(work, count, seed)
            cases = [
                ("aligned", exp["aligned_us"], exp["remote_gb_s"]),
                ("staggered", exp["staggered_us"], exp["remote_gb_s"]),
            ]
            if count == reference_sessions:
                cases += [(f"phase_{width}", width, [reference_bandwidth])
                          for width in exp["intermediate_us"]]
            expected_bytes = Counter()
            for request in workload:
                expected_bytes[(request.tier, request.operation)] += request.size_bytes
            for case, width, bandwidths in cases:
                arrivals = schedule(workload, count, seed, width, work["period_us"])
                for bandwidth in bandwidths:
                    tiers = {
                        "hbm": Tier(memory["hbm_gb_s"], memory["hbm_latency_ns"]),
                        "remote": Tier(bandwidth, memory["remote_latency_ns"]),
                    }
                    timings = list(replay(arrivals, tiers))
                    if len(timings) != len(workload):
                        raise RuntimeError("Request count changed during replay")
                    for tier in TIERS:
                        result = metrics(timings, tier, horizon, bin_ns)
                        if any(result[f"{op}_bytes"] != expected_bytes[(tier, op)]
                               for op in ("read", "write")):
                            raise RuntimeError("Byte count changed during replay")
                        summaries.append({
                            "seed": seed,
                            "sessions": count,
                            "remote_gb_s": bandwidth,
                            "case": case,
                            "phase_window_us": width,
                            "tier": tier,
                            **result,
                        })
                    is_reference = (
                        count == reference_sessions and seed == reference_seed
                        and bandwidth == reference_bandwidth
                        and case in ("aligned", "staggered")
                    )
                    if is_reference:
                        write_replay(output / f"reference_{case}.csv.gz", timings)
                        timelines.extend(queue_timeline(timings, case, start, start + period))
    write_csv(output / "runs.csv", summaries)
    write_csv(output / "queue_timeline.csv", timelines)
    (output / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(f"Replayed {len(summaries) // len(TIERS)} traces. Saved {len(summaries)} tier summaries.")


def main():
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=base / "config" / "experiment.json")
    parser.add_argument("--output", type=Path, required=True,
                        help="New output directory for the completed run")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f"Output path already exists: {output}")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".replay-", dir=output.parent) as temporary:
        staging = Path(temporary) / "results"
        staging.mkdir()
        run_experiment(config, staging)
        staging.rename(output)


if __name__ == "__main__":
    main()
