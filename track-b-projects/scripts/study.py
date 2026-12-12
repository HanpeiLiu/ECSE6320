"""Generate paired agent sessions and run the pinned LLMServingSim study."""

import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import random
import signal
import subprocess
import uuid


STUDY = Path(__file__).resolve().parent.parent
DEFAULT_DEPLOYMENT = STUDY.parent / ".llmservingsim"
NS_PER_MS = 1_000_000


def workload(config, sessions, seed, width_ms, tool_profile):
    rng = random.Random(seed)
    offsets = list(range(sessions))
    rng.shuffle(offsets)
    phase_units = [rank + rng.random() for rank in offsets]
    width = width_ms * NS_PER_MS
    result = []
    for index, phase in enumerate(phase_units):
        def tokens(count):
            return [rng.randrange(1000, 60000) for _ in range(count)]

        prompt = tokens(rng.randint(*config["initial_input_tokens"]))
        requests = []
        for turn in range(config["turns"]):
            response = tokens(rng.randint(*config["output_tokens"]))
            last = turn + 1 == config["turns"]
            wait = 0 if last else rng.randint(*config["tool_wait_ms"]) * NS_PER_MS
            requests.append({
                "input_toks": len(prompt),
                "output_toks": len(response),
                "input_tok_ids": prompt,
                "output_tok_ids": response,
                "tool_duration_ns": wait,
            })
            if not last:
                prompt = prompt + response + tokens(rng.randint(*config["tool_output_tokens"]))
        result.append({
            "session_id": f"session_{index}",
            "instance_slot": index % config["replicas"],
            "arrival_time_ns": NS_PER_MS + (int(phase * width / sessions) if sessions > 1 else 0),
            "sub_requests": requests,
        })
    if tool_profile == "equalized":
        calls = [call for session in result for call in session["sub_requests"][:-1]]
        delay, remainder = divmod(sum(call["tool_duration_ns"] for call in calls), len(calls))
        for index, call in enumerate(calls):
            call["tool_duration_ns"] = delay + (index < remainder)
    return result


def hardware(config, bandwidth):
    """One host, profiled GPU replicas, and an optional shared Type-3 memory pool."""
    instances = []
    for _ in range(config["replicas"]):
        instance = {
            "model_name": config["model"],
            "hardware": config["hardware"],
            "tp_size": 1,
            "num_npus": 1,
            "pd_type": None,
            "npu_mem": {"mem_size": config["hbm_gib"], "mem_bw": config["hbm_gb_s"],
                        "mem_latency": 0},
        }
        if bandwidth:
            instance["placement"] = {
                "default": {"weights": "npu", "kv_loc": "npu", "kv_evict_loc": "cpu"},
                "blocks": [{"blocks": config["cxl_weight_blocks"], "weights": "cxl:0"}],
            }
        instances.append(instance)
    topology = {
        "num_nodes": 1,
        "link_bw": 16,
        "link_latency": 20_000,
        "nodes": [{
            "num_instances": len(instances),
            "cpu_mem": {"mem_size": config["host_dram_gib"], "mem_bw": config["host_dram_gb_s"],
                        "mem_latency": 0},
            "instances": instances,
        }],
    }
    if bandwidth:
        topology["cxl_mem"] = {
            "mem_size": config["cxl_gib"],
            "mem_bw": bandwidth,
            "mem_latency": config["cxl_latency_ns"],
            "num_devices": 1,
        }
    return topology


def build_inputs(config, output, pilot):
    inputs = output / "inputs"
    inputs.mkdir()
    cases = []
    session_counts = (1, 4) if pilot else config["sessions"]
    seeds = config["seeds"][:1] if pilot else config["seeds"]
    architectures = (0, config["primary_cxl_gb_s"])
    if not pilot:
        architectures += tuple(config["sensitivity_cxl_gb_s"])
    for bandwidth in architectures:
        name = f"cxl{bandwidth}" if bandwidth else "hbm"
        path = inputs / f"{name}.json"
        path.write_text(json.dumps(hardware(config, bandwidth), indent=2) + "\n")
    endpoints = [
        ("cohort", config["cohort_window_ms"]),
        ("staggered", config["staggered_window_ms"]),
    ]
    for seed in seeds:
        for sessions in session_counts:
            variants = [(pattern, width, "variable", architectures) for pattern, width in endpoints]
            if not pilot and sessions == config["trace_sensitivity_sessions"]:
                primary = (config["primary_cxl_gb_s"],)
                variants += [(f"spread{width}", width, "variable", primary)
                             for width in config["intermediate_window_ms"]]
                variants += [(pattern, width, "equalized", primary)
                             for pattern, width in endpoints]
            for pattern, width, tool_profile, candidates in variants:
                suffix = "_equalized" if tool_profile == "equalized" else ""
                name = f"n{sessions}_s{seed}_{pattern}{suffix}"
                path = inputs / f"{name}.jsonl"
                path.write_text("".join(json.dumps(row, separators=(",", ":")) + "\n"
                                        for row in workload(config, sessions, seed, width, tool_profile)))
                for bandwidth in candidates:
                    if (bandwidth in config["sensitivity_cxl_gb_s"]
                            and sessions not in config["sensitivity_sessions"]):
                        continue
                    arch = f"cxl{bandwidth}" if bandwidth else "hbm"
                    cases.append({
                        "id": f"{name}_{arch}", "sessions": sessions, "seed": seed, "pattern": pattern,
                        "architecture": arch, "cxl_gb_s": bandwidth, "workload": path.name,
                        "startup_window_ms": width, "tool_profile": tool_profile,
                    })
    (output / "cases.json").write_text(json.dumps(cases, indent=2) + "\n")
    (output / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    return cases


def run_case(case, config, output, deployment, timeout):
    upstream = deployment / "upstream"
    process_dir = output / "runs" / case["id"]
    process_dir.mkdir()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
               TRACKB_MEMORY_ISSUES=str(process_dir / "memory_issues.tsv"),
               TRACKB_MEMORY_EVENTS=str(process_dir / "memory.tsv"),
               TRACKB_KV_EVENTS=str(process_dir / "kv.csv"))
    libraries = [str(deployment / "native" / "lib64"), str(deployment / "native" / "lib")]
    if env.get("LD_LIBRARY_PATH"):
        libraries.append(env["LD_LIBRARY_PATH"])
    env["LD_LIBRARY_PATH"] = os.pathsep.join(libraries)
    args = [
        str(deployment / "venv" / "bin" / "python"), "-m", "serving",
        "--cluster-config", str(output / "inputs" / (case["architecture"] + ".json")),
        "--dataset", os.path.relpath(output / "inputs" / case["workload"], upstream),
        "--output", str(process_dir / "requests.csv"),
        "--run-id", f"trackb-{uuid.uuid4().hex[:12]}",
        "--max-num-batched-tokens", str(config["scheduler_token_budget"]),
        "--max-num-seqs", str(config["scheduler_max_sequences"]),
        "--enable-prefix-caching", "--log-level", "WARNING",
    ]
    log_path = process_dir / "sim.log"
    with log_path.open("w") as log:
        with subprocess.Popen(args, cwd=upstream, env=env, start_new_session=True,
                              stdout=log, stderr=subprocess.STDOUT) as process:
            try:
                status = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                raise RuntimeError(f"{case['id']} timed out. See {log_path}")
    if status:
        raise RuntimeError(f"{case['id']} exited with {status}. See {log_path}")
    for file in ("requests.csv", "kv.csv", "memory_issues.tsv", "memory.tsv"):
        if not (process_dir / file).stat().st_size:
            raise RuntimeError(f"{case['id']} produced an empty {file}")
    return case["id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--deployment", type=Path, default=DEFAULT_DEPLOYMENT)
    parser.add_argument("--config", type=Path, default=STUDY / "config" / "experiment.json")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=240, help="Seconds allowed per simulation")
    parser.add_argument("--pilot", action="store_true")
    options = parser.parse_args()
    output = options.output.resolve()
    deployment = options.deployment.resolve()
    config = json.loads(options.config.read_text())
    output.mkdir(parents=True)
    (output / "runs").mkdir()
    cases = build_inputs(config, output, options.pilot)
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=options.jobs) as executor:
        futures = {
            executor.submit(run_case, case, config, output, deployment, options.timeout): case
            for case in cases
        }
        for future in concurrent.futures.as_completed(futures):
            try:
                print(f"Completed {future.result()}", flush=True)
            except Exception as error:
                failures.append(str(error))
                print(f"Failed {futures[future]['id']}: {error}", flush=True)
    if failures:
        raise SystemExit(f"{len(failures)}/{len(cases)} runs failed")
    print(f"Finished {len(cases)} LLMServingSim runs.", flush=True)


if __name__ == "__main__":
    main()
