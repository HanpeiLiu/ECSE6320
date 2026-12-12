# Cohort Starts and Shared CXL Contention in Agentic LLM Serving

ECSE 4320/6320 Advanced Computer Systems · Track B, Topic 1

## Abstract

We use LLMServingSim 2.0 to ask how closely timed agent starts affect tail latency when two GPU replicas share CXL memory. Across 96 runs with up to 128 sessions, the 64-session cohort at 64 GB/s increased median LLM call p99 from 726.3 to 785.7 ms. The startup gap was also present with all weights in HBM. CXL bandwidth had a larger effect on transfer p99 than the tested arrival patterns.

## Related work

Prior studies document variation in tool waits and persistent state across agent sessions. We test whether initially aligned arrivals persist across later tool calls and affect contention on shared CXL memory. [Yuan et al., Agentic AI Workload Characteristics](https://arxiv.org/abs/2605.26297) · [Chang et al., From LLM Inference to Agentic Workloads](https://arxiv.org/abs/2608.15127)

LLMServingSim 2.0 combines profiled operator timings and continuous batching with ASTRA-Sim. Its authors compare simulations with measured vLLM deployments. We extend the simulator with matched session traces, fixed session-to-replica placement, and per-transfer instrumentation. [Cho et al., ISPASS 2026](https://arxiv.org/abs/2602.23036) · [Upstream CXL model](https://llmservingsim.ai/docs/examples/memory-tiers/cxl-memory)

## Architecture

```mermaid
flowchart LR
  S[Tool-using sessions] --> R[Fixed session placement]
  R --> G0[GPU replica 0]
  R --> G1[GPU replica 1]
  G0 --- H0[Private HBM model]
  G1 --- H1[Private HBM model]
  G0 --- C[Shared CXL device]
  G1 --- C
  G0 --- D[Host DRAM]
  G1 --- D
```

One host runs two independently batched Llama-3.1-8B replicas, each on a profiled RTX PRO 6000 with 96 GiB of local memory and 1,597 GB/s nominal bandwidth. Host DRAM has 256 GiB and 256 GB/s. The **HBM-resident** control keeps all weights local. The **CXL** configuration puts decoder blocks 0 and 1 on a shared 64 GiB device with a 250 ns base latency and 32, 64, or 128 GB/s of bandwidth. Active KV stays in HBM in both configurations. CXL service uses ASTRA-Sim's analytical queue.

The patches record explicit host and CXL transfers on issue and completion, with rank, tier, direction, bytes, and timestamps. The HBM KV counters record logical demand. A read counts each scheduled query group's existing KV history once, and a write counts its new KV entries.

## Method

Each synthetic session has four LLM turns. Seeded draws give 256–512 initial prompt tokens, 32–96 tool-result tokens between calls, 4–8 generated tokens per call, and waits of 50–125 ms. Token IDs preserve prefix reuse, and session index fixes replica assignment. Paired runs reuse the same traces and spread the first arrivals within **1 ms** (cohort) or **120 ms** (staggered baseline). The single-session control uses a common start. Each later call arrives at the previous call's completion plus the tool wait. Batching can therefore change transfer volume and the duration of the observation window. [Upstream session semantics](https://llmservingsim.ai/docs/workloads/jsonl-format#agentic-format)

| Experiment | Design | Runs |
|---|---|---:|
| Main | 1, 4, 16, 64, and 128 sessions. HBM-resident or 64 GB/s CXL. Both startup patterns and three seeds. | 60 |
| Bandwidth sensitivity | 16 and 64 sessions. Additional CXL bandwidths of 32 and 128 GB/s. Both startup patterns and three seeds. | 24 |
| Trace sensitivity | 64 sessions and 64 GB/s CXL. Additional 30 and 60 ms windows, plus equalized tool waits at the 1 and 120 ms endpoints. Three seeds. | 12 |

The equalized profile redistributes the same total wait time across nonterminal calls to within 1 ns per call. Token sequences and placement stay fixed.

**Metrics.** The run window spans first arrival to last completion. Decode throughput is generated tokens per second, and bandwidth utilization is delivered bytes per second divided by nominal bandwidth. Busy time includes fixed device latency. Transfers wait from issue to service start and remain outstanding through completion. The summary includes tier traffic and read shares, 1 ms CXL arrival peaks, 10 ms post-tool resume peaks, and HBM prompt prefix hit rate. Percentiles use nearest ranks within each run. Figures show medians and ranges across seeds. The HBM-resident control leaves CXL transfer percentiles blank.

## Results

### Session startup

![Serving p99 by concurrency and topology](../results/figures/serving_tail.png)

*Figure 1. Call p99 includes scheduling and generation, measured within an LLM invocation. Session p99 additionally includes waits between invocations and is recorded in the results table.*

| Sessions | Topology | Staggered call p99, ms | Cohort call p99, ms | Staggered CXL transfer p99, ms | Cohort CXL transfer p99, ms |
|---:|---|---:|---:|---:|---:|
| 16 | HBM-resident | 182.94 | 223.65 | N/A | N/A |
| 16 | CXL 64 GB/s | 350.38 | 382.74 | 18.06 | 19.67 |
| 64 | HBM-resident | 555.01 | 630.12 | N/A | N/A |
| 64 | CXL 64 GB/s | 726.28 | 785.67 | 21.45 | 22.20 |
| 128 | HBM-resident | 1,110.47 | 1,209.63 | N/A | N/A |
| 128 | CXL 64 GB/s | 1,330.50 | 1,429.91 | 20.34 | 20.79 |

At 64 sessions, the cohort increases call p99 by 13.5% in the HBM-resident system and by 8.2% with shared CXL, comparing the displayed medians. The effect therefore appears even when every weight is local. With CXL, transfer p99 rises by about 3.5% and median device busy time is 68.1% in the cohort versus 68.9% in the staggered runs. Later arrivals partly lose the initial alignment. The median peak number of post-tool resumes in a 10 ms bin is 7 for the cohort and 8 for the staggered pattern at this design point.

### Memory traffic and bandwidth

For 64-session CXL cohorts at 64 GB/s, median call p50/p95/p99 is 266.44/724.04/785.67 ms. Median CXL transfer p50/p95/p99 is 7.60/16.52/22.20 ms. The HBM prefix hit share is 69.4% of prompt tokens.

| Tier | Read bytes | Write bytes | Read share | Bandwidth or logical demand |
|---|---:|---:|---:|---|
| HBM KV, logical | 93.55 GB | 5.27 GB | 94.7% | 54.23 GB/s logical KV demand |
| Host DRAM, explicit | 161 kB | 6.1 kB | 96.4% | Under 0.001% of 256 GB/s |
| Shared CXL, explicit | 80.27 GB | 0 B | 100% | 43.55 GB/s, 68.04% of 64 GB/s |

The shared CXL device has a median peak of 22 outstanding transfers, including up to 21 waiting transfers. Host DRAM has a median peak of one outstanding transfer. The 1 ms CXL peak arrival rate counts tensors made eligible in that interval and can exceed the link's service rate.

![Transfer p99 and bandwidth utilization by CXL bandwidth](../results/figures/cxl_sensitivity.png)

*Figure 2. At 64 sessions, increasing CXL bandwidth reduces transfer p99 and the fraction of nominal bandwidth used.*

At 64 sessions, cohort transfer p99 falls from 43.15 to 22.20 to 10.23 ms as CXL capacity increases from 32 to 64 to 128 GB/s. Cohort call p99 falls from 1,045.26 to 785.67 to 689.63 ms. At the highest bandwidth, median CXL transfer p99 is slightly lower for the cohort than for the staggered workload, even though call p99 remains higher. The device queue alone does not determine the serving tail. The full [summary](../results/summary.csv) also reports throughput, tier bytes, all percentiles, and locality and arrival statistics.

![CXL queue over the first 400 ms](../results/figures/cxl_queue.png)

*Figure 3. Both groups share the same CXL device. The plot shows exact queue changes for seed 17 with 64 sessions and 64 GB/s of CXL bandwidth.*

### Trace sensitivity

![Startup window and tool wait sensitivity](../results/figures/trace_sensitivity.png)

*Figure 4. Initial arrival spread and tool-wait variability affect different parts of the trace. Each point is a three-seed median, with minimum and maximum shown.*

At 64 sessions and 64 GB/s, the 1, 30, 60, and 120 ms startup windows yield call p99s of 785.67, 793.00, 775.60, and 726.28 ms with variable waits. The 30 ms point challenges the assumption that a modest widening always improves the tail. Equalizing tool waits at the same mean changes the 1 ms endpoint from 785.67 to 783.25 ms and the 120 ms endpoint from 726.28 to 731.21 ms. The median peak post-tool resume count rises from 7 to 10 and 8 to 10, respectively. In this configuration, initial arrival spread has the larger effect on call p99, while the wait distribution changes how later resumes cluster.

## Verification and limitations

The [validator](../scripts/analyze.py) matches all 17,136 invocations to their input tokens, replica, and closed-loop release time. It matches all 85,058 explicit transfers and their bytes across issue and completion logs. It also checks CXL service times and nonoverlapping device service. HBM-resident runs produce zero CXL transfers, and single-session pairs give identical results. A clean installation reran all 96 cases and reproduced the metrics, timeline, and raw archives byte for byte. [Reproduction commands](../README.md)

An early parallel run exposed a shared temporary memory configuration in the upstream backend. The patch isolates that configuration per process. Validated transfer service times confirm that each run uses its intended parameters.

The findings apply to synthetic sessions, profiled GPU timing, logical HBM KV demand, and analytical CXL transfers for two fixed decoder blocks. Trace sensitivity covers one 64-session configuration across three seeds. Public agent traces and measured CXL timing would test how well the results transfer to deployment scenarios.
