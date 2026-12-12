"""Validate all completed simulations and summarize request and memory traces."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median, pstdev
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


NS_PER_MS = 1_000_000


def read_rows(path, delimiter=","):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream, delimiter=delimiter))


def percentiles(values):
    values = sorted(values)
    return {
        f"p{p}": values[(p * len(values) + 99) // 100 - 1] / NS_PER_MS if values else None
        for p in (50, 95, 99)
    }


def backlog_events(intervals):
    updates = Counter()
    for start, end in intervals:
        if start < end:
            updates[start] += 1
            updates[end] -= 1
    outstanding = 0
    for time, delta in sorted(updates.items()):
        outstanding += delta
        assert outstanding >= 0
        yield time, outstanding
    assert outstanding == 0


def session_results(requests, workload):
    by_session = defaultdict(list)
    for req in requests:
        by_session[req["session_id"]].append(req)
    assert by_session.keys() == {session["session_id"] for session in workload}
    for session in workload:
        turns = sorted(by_session[session["session_id"]], key=lambda req: int(req["sub_request_index"]))
        assert len(turns) == len(session["sub_requests"])
        arrival = session["arrival_time_ns"]
        for index, (row, spec) in enumerate(zip(turns, session["sub_requests"])):
            assert int(row["sub_request_index"]) == index
            assert int(row["instance id"]) == session["instance_slot"]
            assert int(row["input"]) == spec["input_toks"]
            assert int(row["output"]) == spec["output_toks"]
            assert int(row["arrival"]) == arrival, (row, arrival)
            end = int(row["end_time"])
            assert 0 < int(row["TTFT"]) <= end - arrival == int(row["latency"])
            arrival = end + spec["tool_duration_ns"]
    return [
        max(int(row["end_time"]) for row in group) -
        min(int(row["arrival"]) for row in group)
        for group in by_session.values()
    ]


def summarize(source, case, config, workload):
    folder = source / "runs" / case["id"]
    requests = read_rows(folder / "requests.csv")
    sessions = session_results(requests, workload)
    last_end = max(int(row["end_time"]) for row in requests)
    first_arrival = min(int(row["arrival"]) for row in requests)
    span = last_end - first_arrival
    total_tokens = sum(int(row["output"]) for row in requests)
    traffic = Counter()
    cxl = []
    host = []
    transfer_nodes = set()
    completed = read_rows(folder / "memory.tsv", "\t")
    issued = read_rows(folder / "memory_issues.tsv", "\t")
    fields = ("rank", "iteration", "node", "tier", "device", "op", "name", "bytes", "arrival_ns")
    assert Counter(tuple(row[field] for field in fields) for row in issued) == Counter(
        tuple(row[field] for field in fields) for row in completed
    ), case
    for event in completed:
        row = {key: int(event[key]) for key in ("rank", "iteration", "node", "tier", "device",
                                                "bytes", "arrival_ns", "start_ns", "complete_ns")}
        node = row["rank"], row["iteration"], row["node"]
        assert node not in transfer_nodes, (case["id"], node)
        transfer_nodes.add(node)
        assert first_arrival <= row["arrival_ns"] <= row["start_ns"] <= row["complete_ns"] <= last_end
        assert event["op"] in ("read", "write")
        traffic[row["tier"], event["op"]] += row["bytes"]
        if row["tier"] == 3:
            expected_ns = config["cxl_latency_ns"] + row["bytes"] // case["cxl_gb_s"]
            assert row["complete_ns"] - row["start_ns"] == expected_ns, (case["id"], row)
            assert event["op"] == "read" and "_WEIGHT" in event["name"]
            cxl.append(row)
        elif row["tier"] == 2:
            host.append(row)
    assert bool(cxl) == bool(case["cxl_gb_s"]), case
    previous_end = 0
    for event in sorted(cxl, key=lambda item: (item["start_ns"], item["complete_ns"])):
        assert event["device"] == 0 and event["start_ns"] >= previous_end, (case["id"], event)
        previous_end = event["complete_ns"]
    logical_kv = read_rows(folder / "kv.csv")
    assert logical_kv
    hbm_read = sum(int(row["rank_kv_read_bytes"]) for row in logical_kv)
    hbm_write = sum(int(row["rank_kv_write_bytes"]) for row in logical_kv)
    host_total = traffic[2, "read"] + traffic[2, "write"]
    cxl_total = traffic[3, "read"] + traffic[3, "write"]
    waits = [call["tool_duration_ns"] for session in workload for call in session["sub_requests"][:-1]]
    resumed = Counter(int(req["arrival"]) // (10 * NS_PER_MS) for req in requests
                      if int(req["sub_request_index"]) > 0)
    arrival_bins = Counter()
    for event in cxl:
        arrival_bins[event["arrival_ns"] // NS_PER_MS] += event["bytes"]
    busy = sum(event["complete_ns"] - event["start_ns"] for event in cxl)
    queued = list(backlog_events((event["arrival_ns"], event["start_ns"]) for event in cxl))
    in_flight = backlog_events((event["arrival_ns"], event["complete_ns"]) for event in cxl)
    host_in_flight = backlog_events((event["arrival_ns"], event["complete_ns"]) for event in host)
    summary = {
        **case,
        "requests": len(requests),
        "decode_tokens": total_tokens,
        "span_ms": span / NS_PER_MS,
        "decode_tokens_s": total_tokens * 1e9 / span,
        "resume_peak_per_10ms": max(resumed.values(), default=0),
        "tool_wait_mean_ms": sum(waits) / len(waits) / NS_PER_MS,
        "tool_wait_sd_ms": round(pstdev(waits) / NS_PER_MS, 6),
        "verified_transfers": len(completed),
        "hbm_prefix_hit_pct": 100 * sum(int(row["npu_cache_hit_tokens"]) for row in requests)
                              / sum(int(row["input"]) for row in requests),
        "hbm_logical_kv_read_bytes": hbm_read,
        "hbm_logical_kv_write_bytes": hbm_write,
        "hbm_logical_kv_read_pct": 100 * hbm_read / (hbm_read + hbm_write),
        "hbm_logical_kv_gb_s": (hbm_read + hbm_write) / span,
        "host_read_bytes": traffic[2, "read"],
        "host_write_bytes": traffic[2, "write"],
        "host_read_pct": 100 * traffic[2, "read"] / host_total if host_total else None,
        "host_mean_gb_s": host_total / span,
        "host_bw_util_pct": 100 * host_total / span / config["host_dram_gb_s"],
        "host_peak_outstanding": max((count for _, count in host_in_flight), default=0),
        "cxl_read_bytes": traffic[3, "read"],
        "cxl_write_bytes": traffic[3, "write"],
        "cxl_read_pct": 100 * traffic[3, "read"] / cxl_total if cxl_total else None,
        "cxl_transfers": len(cxl),
        "cxl_mean_gb_s": cxl_total / span,
        "cxl_bw_util_pct": 100 * cxl_total / span / case["cxl_gb_s"] if cxl else None,
        "cxl_peak_arrival_gb_s": max(arrival_bins.values(), default=0) / NS_PER_MS,
        "cxl_busy_pct": 100 * busy / span,
        "cxl_peak_waiting": max((count for _, count in queued), default=0),
        "cxl_peak_outstanding": max((count for _, count in in_flight), default=0),
    }
    assert summary["cxl_busy_pct"] <= 100, case
    metrics = {
        "call": [int(row["latency"]) for row in requests],
        "ttft": [int(row["TTFT"]) for row in requests],
        "session": sessions,
        "host_transfer": [row["complete_ns"] - row["arrival_ns"] for row in host],
        "cxl_transfer": [row["complete_ns"] - row["arrival_ns"] for row in cxl],
        "cxl_queue": [row["start_ns"] - row["arrival_ns"] for row in cxl],
    }
    for label, values in metrics.items():
        summary.update({f"{label}_{key}_ms": value for key, value in percentiles(values).items()})
    return summary, queued


def write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def save_raw(source, output, cases):
    for arch in sorted({case["architecture"] for case in cases}):
        paths = [source / "config.json", source / "cases.json"]
        selected = [case for case in cases if case["architecture"] == arch]
        paths.append(source / "inputs" / f"{arch}.json")
        paths += sorted({source / "inputs" / case["workload"] for case in selected})
        paths += [source / "runs" / case["id"] / filename for case in selected
                  for filename in ("requests.csv", "memory_issues.tsv", "memory.tsv", "kv.csv")]
        with ZipFile(output / f"raw_{arch}.zip", "w") as archive:
            for path in paths:
                archive.writestr(ZipInfo(path.relative_to(source).as_posix()), path.read_bytes(),
                                 ZIP_DEFLATED, compresslevel=6)


def analyze(source, output):
    config = json.loads((source / "config.json").read_text())
    cases = json.loads((source / "cases.json").read_text())
    paired = {}
    tool_pairs = {}
    one_session = {}
    rows, timeline = [], []
    for case in cases:
        path = source / "inputs" / case["workload"]
        workload = [json.loads(line) for line in path.read_text().splitlines()]
        fixed = [{key: value for key, value in session.items() if key != "arrival_time_ns"}
                 for session in workload]
        pair = case["seed"], case["sessions"], case["tool_profile"]
        assert fixed == paired.setdefault(pair, fixed), case
        waits = [call["tool_duration_ns"] for session in fixed for call in session["sub_requests"][:-1]]
        no_delays = [
            (session["session_id"], session["instance_slot"],
             [{key: value for key, value in call.items() if key != "tool_duration_ns"}
              for call in session["sub_requests"]])
            for session in fixed
        ]
        tools_control = no_delays, sum(waits)
        assert tools_control == tool_pairs.setdefault(pair[:2], tools_control), case
        if case["tool_profile"] == "equalized":
            assert max(waits) - min(waits) <= 1, case
        assert all(NS_PER_MS <= session["arrival_time_ns"] <
                   (1 + case["startup_window_ms"]) * NS_PER_MS for session in workload), case
        result, queued = summarize(source, case, config, workload)
        if case["sessions"] == 1:
            comparable = {key: value for key, value in result.items()
                          if key not in ("id", "workload", "pattern", "startup_window_ms")}
            reference = case["seed"], case["architecture"]
            assert comparable == one_session.setdefault(reference, comparable), case
        rows.append(result)
        if ((case["sessions"], case["seed"], case["cxl_gb_s"]) ==
                (config["trace_sensitivity_sessions"], config["seeds"][0], config["primary_cxl_gb_s"])
                and case["pattern"] in ("cohort", "staggered") and case["tool_profile"] == "variable"):
            timeline.extend({"pattern": case["pattern"], "time_ms": time / NS_PER_MS, "waiting": n}
                            for time, n in queued)
    output.mkdir(parents=True, exist_ok=True)
    write_rows(output / "summary.csv", rows)
    if timeline:
        write_rows(output / "queue_timeline.csv", timeline)
    save_raw(source, output, cases)
    print(f"Verified {len(cases)} runs, {sum(row['requests'] for row in rows):,} calls, "
          f"and {sum(row['verified_transfers'] for row in rows):,} matched memory transfers.")
    if len(cases) > 8:
        for architecture in ("hbm", "cxl64"):
            for pattern in ("cohort", "staggered"):
                sample = [row for row in rows if row["architecture"] == architecture
                          and row["pattern"] == pattern and row["sessions"] == config["trace_sensitivity_sessions"]
                          and row["tool_profile"] == "variable"]
                if sample:
                    print(architecture, pattern, f"p99 = {median(row['call_p99_ms'] for row in sample):.3f} ms")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    analyze(args.source, args.output)
