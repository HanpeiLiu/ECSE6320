# Session Resume Bursts and Memory Tail Latency in Agentic LLM Inference

ECSE 4320/6320 Advanced Computer Systems · Track B, Topic 1

## Abstract

This project isolates the effect of cross-session resume timing on memory tail latency. A deterministic trace generator models decode-side KV traffic from tool-using sessions. A two-tier FIFO replay compares 0.2 ms alignment and 26 ms staggering using identical transactions and a common observation window. Across five paired seeds, 64 sessions at 64 GB/s of remote capacity produced a median remote p99 of 19.571 ms when aligned and 0.304 ms when staggered. Both cases offered 41.03 GB/s and kept the remote tier busy for 64.1% of the observation window. At 32 GB/s, both accumulated backlog. The experiments identify where timing dispersion helps and where average demand already exceeds service capacity.

## Context and question

Agentic workloads repeatedly enter inference, call tools, and preserve state across turns. Yuan et al. characterize this structure and report substantial reuse of previously seen context when context caching is effective. Chang et al. document idle-but-live production sessions and variation in bottlenecks across applications. These observations motivate the synthetic session phases and growing prefixes in this study. [Yuan et al., 2026](https://arxiv.org/abs/2605.26297) · [Chang et al., 2026](https://arxiv.org/abs/2608.15127)

PagedAttention describes KV reads during decoding and appending KV state for each generated token. BurstGPT documents arrival burstiness in production LLM serving. CHoRD shows why placement and scheduling affect inference data movement on chiplet GPUs. This experiment holds placement and transaction volume constant to isolate the effect of cross-session resume phases on memory queues. [Kwon et al., 2023](https://arxiv.org/abs/2309.06180) · [Wang et al., BurstGPT](https://arxiv.org/abs/2401.17644) · [Liu et al., CHoRD](https://research.ibm.com/publications/chord-coordinating-scheduling-and-data-placement-for-efficient-deep-neural-network-inference-on-chiplet-based-gpus)

## Method

**Workload.** Each session has ten 30 ms periods. It starts with 384–768 context tokens. Each subsequent tool return adds 16–64 context tokens, and each resume generates 4–8 decode tokens at fixed 500 µs issue intervals. The remaining time in a period represents tool waiting. The random draws are uniform over their integer ranges. The simulator uses 16 KiB of KV state per token, derived from two tensors, eight modeled layers, four KV heads, 128 elements per head, and two bytes per element. Every decode token scans its current KV prefix and appends one token's KV state. The generator distributes read chunks of up to 1 MiB over the first 50 µs of each modeled token interval. Placement assigns a quarter of context positions to the remote tier, rounded down. The same placement rule determines writes. Tool-return prefill traffic is outside the decode-only scope.

**Memory.** Local HBM and the remote tier each have an independent, work-conserving FIFO. A transfer takes the ceiling of request bytes divided by tier bandwidth in bytes per nanosecond. Propagation latency is added after transfer and can overlap subsequent transfers. HBM bandwidth and propagation are 800 GB/s and 150 ns. Remote bandwidth varies over 32, 64, and 128 GB/s with 400 ns of propagation. These parameters describe a hypothetical hierarchy. Requests are issued open loop, so previous completions do not change scheduled arrival times. Integer nanosecond arrival ties follow deterministic input order.

**Pairing.** A seeded permutation assigns sessions to strata, and a seeded draw locates each session within its stratum. The same phase ranks are scaled into a 0.2 ms window in the aligned case and a 26 ms window in the staggered baseline. A session keeps its phase across all ten periods. Every request in each pair has the same session, turn, token, tier, operation, bytes, and session-relative arrival time. Both workloads fit inside the same 300 ms arrival window. We test 1, 4, 16, 64, and 128 sessions at each remote bandwidth over five seeds. At 64 sessions and 64 GB/s we add 2 ms and 8 ms phase windows. In total, 160 replays produce 320 per-tier rows.

**Measurement.** Latency is request arrival to completion. Percentiles use the nearest rank over all arrivals, with completions beyond 300 ms retained for latency statistics. Delivered bandwidth and transfer utilization use the fixed 300 ms window. Peak arrival bandwidth is the largest byte count in a 250 µs bin divided by the bin width. Peak waiting counts requests that have yet to start transfer. Peak outstanding includes waiting, transferring, and propagating requests. KV prefix overlap counts bytes from the same session's previous decode prefix at the same tier. It measures trace reuse at the modeled prefix granularity. All figure bands show the minimum and maximum over five seeds.

## Results

![Request p99 by session count and available bandwidth](results/figures/p99_sweep.png)

*Figure 1. Medians and ranges of per-run p99. Panel y-axes are logarithmic and have different limits.*

| Sessions | Remote capacity (GB/s) | Offered remote (GB/s) | Staggered p99 (ms) | Aligned p99 (ms) | Median paired ratio |
|---:|---:|---:|---:|---:|---:|
| 1 | 64 | 0.63 | 0.0266 | 0.0266 | 1.0× |
| 16 | 64 | 10.30 | 0.078 | 2.586 | 32.2× |
| 64 | 32 | 41.03 | 88.585 | 108.846 | 1.24× |
| 64 | 64 | 41.03 | 0.304 | 19.571 | 64.4× |
| 64 | 128 | 41.03 | 0.052 | 8.073 | 150.6× |
| 128 | 64 | 82.55 | 90.046 | 110.948 | 1.24× |
| 128 | 128 | 82.55 | 0.154 | 19.361 | 125.9× |

The 64 GB/s reference case has the same offered and delivered rate in both schedules. Its median remote p50/p95/p99 is **43.5/195.2/303.8 µs** when staggered and **8,198.4/17,338.1/19,570.8 µs** when aligned. Peak arrivals rise from 114.4 to 1,036.1 GB/s in 250 µs bins. Median peak outstanding requests rise from 33 to 1,501, including 32 and 1,500 waiting requests respectively. HBM also develops a tail, with median p99 changing from 2.95 µs to 2.31 ms, even though its transfer utilization stays near 15.4%.

Across the observation window, median remote traffic contains 12.29 GB of reads and 15.71 MB of writes. Median HBM traffic contains 36.98 GB of reads and 47.46 MB of writes. Reads account for about 99.87% of bytes on each tier, with about 97.9% of read bytes revisiting the same session's previous prefix. These shares are identical across each pair by construction. The experiment changes when the repeated traffic arrives.

![Queue depth over turn 10 for the representative trace pair](results/figures/queue_timeline.png)

*Figure 2. The turn-10 queue for seed 17 and 64 sessions. The aligned local queue peaks at 2,175 waiting requests and the remote queue peaks at 1,544. The staggered peaks are 9 and 28 respectively. The longer remote drain explains its larger p99.*

**Capacity and the negative control.** At 64 sessions and 32 GB/s, about 41 GB/s arrives on average and only about 32 GB/s can complete within the observation window. The remote backlog takes about 86–87 ms to drain after the window in both schedules. At 128 sessions, demand grows to 82.55 GB/s and the same overload pattern appears at 64 GB/s. These p99s characterize finite overloaded replays. With 128 GB/s at 128 sessions, both schedules deliver their full offered load in the window and the p99 gap reappears. A single session yields identical p99 across both schedules for every bandwidth and seed, as expected when changing its phase only shifts its timeline.

![Remote arrival peak and p99 by phase dispersion](results/figures/phase_sensitivity.png)

*Figure 3. At 64 sessions and 64 GB/s, spreading the phases across 0.2, 2, 8, and 26 ms yields median remote p99s of 19.57, 18.30, 13.42, and 0.304 ms. A 2 ms spread approximately halves the measured peak arrival rate while leaving substantial queued work, so peak rate alone understates how long the burst overwhelms service.*

## Validation and limitations

The hand-calculated validation checks transfers with simultaneous arrivals, propagation overlap, an independent HBM write, partial observation-window utilization, and backlog drain. The sweep checks per-tier request counts, read/write bytes, prefix overlap, and offered rate within each pair. The saved reference logs independently reproduce the timing order and all reported latency percentiles. The single-session invariant held for all tested seeds and bandwidths. Repeating the full experiment reproduced the saved data byte for byte on the reference system.

The fixed 30 ms periods and strong phase alignment are controlled stress inputs. The raw arrival rate depends on the 50 µs issue span and 250 µs measurement bin. The prefix scan and aggregated transfer chunks are modeling choices. Shared weights, prefill, batching, cache reuse inside the attention kernel, finite in-flight credits, compute backpressure, and address-dependent DRAM behavior are outside the model. A real serving stack can reshape the offered traffic through these mechanisms. The measured delays apply to modeled memory requests. Tool duration and token or job latency require a model that feeds completion back into future arrivals.

The immediate follow-up is to measure resume-gap distributions from a public agent trace and compare open-loop replay with a feedback model that gates the next decode token on prior memory completion. That would test how much of the large p99 gap survives a realistic arrival process and finite in-flight demand.

## Reproduce the FIFO study

Run from the repository root with Python 3.9 or newer. Use a fresh output directory.

```bash
cd track-b-projects
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python validate.py --results results
.venv/bin/python run.py --output reproduced
.venv/bin/python validate.py --results reproduced
.venv/bin/python plot.py reproduced
```

[Proposal](PROPOSAL.md) · [Model](model.py) · [Configuration](config/experiment.json) · [Per-tier metrics](results/runs.csv) · [Reference logs](results)
