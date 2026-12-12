# Cohort Starts and Shared CXL Contention in Agentic LLM Serving

ECSE 4320/6320 Advanced Computer Systems · Track B, Topic 1

## Abstract

We extend LLMServingSim 2.0 to study closed-loop tool-using agent sessions on two GPU replicas with private local memory and optional shared CXL memory. An 84-run experiment spans up to 128 sessions and covers 14,064 LLM invocations. At 64 sessions and 64 GB/s of CXL bandwidth, cohort startup increased median per-run LLM call p99 from 726.3 ms to 785.7 ms. CXL transfer p99 moved from 21.45 ms to 22.20 ms. At the same concurrency, increasing CXL bandwidth from 32 to 128 GB/s reduced cohort CXL transfer p99 from 43.15 ms to 10.23 ms. Session startup and shared memory capacity both affect tail latency, with distinct effects at the serving and transfer levels.

## Related work

Agentic workloads repeatedly invoke LLMs, wait for tools, and carry KV state across turns. Prior workload studies document that state and tool behavior vary across sessions. This project isolates the initial session arrival spread and follows later calls through closed-loop dependencies. [Yuan et al., Agentic AI Workload Characteristics](https://arxiv.org/abs/2605.26297) · [Chang et al., From LLM Inference to Agentic Workloads](https://arxiv.org/abs/2608.15127)

The base simulator, LLMServingSim 2.0, uses profiled operator timings, continuous batching, and ASTRA-Sim for system-level modeling. Its authors compare simulations with measured vLLM deployments. Our study uses its bundled RTX PRO 6000 Llama-3.1-8B profile and adds a separate workload, architecture, and trace instrumentation. [Cho et al., ISPASS 2026](https://arxiv.org/abs/2602.23036) · [Upstream CXL model](https://llmservingsim.ai/docs/examples/memory-tiers/cxl-memory)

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

One host runs two independent RTX PRO 6000 model instances, each with a TP1 Llama-3.1-8B replica, 96 GiB of modeled local accelerator memory, and a nominal local bandwidth of 1,597 GB/s. Host memory is configured at 256 GiB and 256 GB/s. The **HBM-resident** hardware control keeps every weight local. The **CXL** configuration sends weights from decoder blocks 0 and 1 to one shared 64 GiB memory device with per-transfer latency of 250 ns and capacity of 32, 64, or 128 GB/s. Both configurations keep active KV on the GPU. This topology is a modeled design point. GPU execution uses the bundled profiles and CXL service uses ASTRA-Sim's analytical device queue.

The memory patch captures arrival, service start, completion, rank, tier, read/write direction, and bytes for explicit ASTRA-Sim memory operations. The scheduler emits logical HBM KV read and write volumes per batch. Logical read volume counts previously computed KV history once per scheduled query group. Logical write volume counts new KV entries. These estimates describe tensor demand at the scheduler boundary. Local GPU operator execution includes profiled costs, while explicit device bandwidth and queue measurements in this study come from the CXL model.

## Method

Sessions contain four LLM turns. A seeded generator draws 256–512 initial prompt tokens, 32–96 tool-result tokens between calls, 4–8 generated tokens per call, and 50–125 ms of tool delays. Token IDs preserve each session's prefix across turns. Sessions are assigned to the two replicas by session index. Both patterns keep all token IDs, output lengths, tool delays, and instance assignments fixed. The cohort pattern spreads first arrivals within 1 ms. The staggered baseline uses 120 ms. The 1-session control uses one common start time. Later arrivals equal the observed predecessor completion plus its tool delay, so realized transfer volume and completion window can differ between the patterns as batching changes. [Upstream session semantics](https://llmservingsim.ai/docs/workloads/jsonl-format#agentic-format)

We run 1, 4, 16, 64, and 128 sessions in both architectures, using three paired seeds and 64 GB/s for the shared CXL main grid. The bandwidth sensitivity adds 32 and 128 GB/s at 16 and 64 sessions, producing 84 completed runs. Each run yields one recording per invocation, one per explicit transfer, and one per scheduled KV batch. The p50/p95/p99 fields use nearest ranks within each run. Figure lines show the median across seeds and shaded areas show the seed range. Utilization is the fraction of the interval from first arrival to last invocation completion that the shared device is occupied.

## Results

![Serving p99 by concurrency and topology](results/figures/serving_tail.png)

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

For 64-session CXL cohorts at 64 GB/s, median logical HBM KV traffic is 93.55 GB of reads and 5.27 GB of writes. The HBM prefix hit share is 69.4% of prompt tokens. Explicit CXL traffic is 80.27 GB of weight reads. Explicit host traffic is about 161 kB of reads and 6.1 kB of writes. The shared device averages 43.55 GB/s, with a median peak of 22 outstanding transfers, including up to 21 waiting transfers. The 1 ms peak arrival rate counts tensors made eligible in that interval and can exceed the link's service rate.

![Transfer p99 and busy time by CXL bandwidth](results/figures/cxl_sensitivity.png)

*Figure 2. At 64 sessions, more CXL bandwidth reduces transfer p99 and the fraction of time the shared device is occupied.*

At 64 sessions, cohort transfer p99 falls from 43.15 to 22.20 to 10.23 ms as CXL capacity increases from 32 to 64 to 128 GB/s. Cohort call p99 falls from 1,045.26 to 785.67 to 689.63 ms. At the highest bandwidth, median CXL transfer p99 is slightly lower for the cohort than for the staggered workload, even though call p99 remains higher. The device queue alone does not determine the serving tail. The full [summary](results/summary.csv) also reports throughput, tier bytes, all percentiles, and locality and arrival statistics.

![CXL queue over the first 400 ms](results/figures/cxl_queue.png)

*Figure 3. Both groups share the same CXL device. The plot shows exact queue changes for seed 17 with 64 sessions and 64 GB/s of CXL bandwidth.*

## Verification and limitations

The stock upstream quickstart completed two bundled requests on the native installation. The study checks each invocation's identity, tokens, instance, and closed-loop release time against its input. For every explicit CXL transfer, the validator checks that service time equals the configured latency plus integer bytes divided by selected bandwidth, and that service intervals do not overlap on the shared device. The HBM-resident runs produce zero CXL events. All single-session pairs match while changing only the pattern label. A second complete 84-run simulation produced byte-identical summary, timeline, and raw data archives.

An initial run exposed a shared temporary file in the upstream analytical backend's memory configuration loader. Each simulation now uses process-specific files beside its own generated configuration. The reported experiments were regenerated with that fix, and their per-transfer timing checks confirm each run used its intended memory parameters.

The timings describe a profile-driven simulation and analytical CXL model. HBM KV figures are logical demand, at scheduled-query-group granularity. CXL transfers here stream weights for a fixed pair of decoder blocks. Token lengths and tool delays are seeded synthetic inputs. Alternative workload sources, hardware placement policies, and real device measurements are follow-up work.
