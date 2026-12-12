# Cohort Starts and Shared CXL Contention in Agentic LLM Serving

ECSE 4320/6320 Advanced Computer Systems · Track B, Topic 1

## Abstract

We extend LLMServingSim 2.0 to study closed-loop tool-using agent sessions on two GPU replicas with private local memory and optional shared CXL memory. The experiment includes 96 runs and 17,136 LLM invocations, with up to 128 sessions. At 64 sessions and 64 GB/s of CXL bandwidth, cohort startup increased median per-run LLM call p99 from 726.3 ms to 785.7 ms. CXL transfer p99 moved from 21.45 ms to 22.20 ms. At the same concurrency, widening the startup window had a nonmonotonic effect on call p99, while increasing CXL bandwidth from 32 to 128 GB/s reduced cohort transfer p99 from 43.15 ms to 10.23 ms.

## Related work

Agentic workloads repeatedly invoke LLMs, wait for tools, and carry KV state across turns. Prior workload studies document variation in state and tool behavior across sessions. That variation motivates testing whether initially aligned arrivals persist after tool calls and whether the remaining alignment is visible in a shared CXL queue. This study quantifies both effects with matched token sequences and controlled startup windows. [Yuan et al., Agentic AI Workload Characteristics](https://arxiv.org/abs/2605.26297) · [Chang et al., From LLM Inference to Agentic Workloads](https://arxiv.org/abs/2608.15127)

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

The memory patch records each explicit ASTRA-Sim transfer on issue and again on completion. The event traces include rank, tier, read/write direction, bytes, and timing. The scheduler emits logical HBM KV read and write volumes per batch. Logical read volume counts previously computed KV history once per scheduled query group. Logical write volume counts new KV entries. These estimates describe tensor demand at the scheduler boundary. GPU operator timing comes from upstream profiles. The host and CXL event logs supply explicit transfer timing and bandwidth demand.

## Method

Sessions contain four LLM turns. A seeded generator draws 256–512 initial prompt tokens, 32–96 tool-result tokens between calls, 4–8 generated tokens per call, and 50–125 ms of tool delays. Token IDs preserve each session's prefix across turns. Sessions are assigned to the two replicas by session index. Both patterns keep all token IDs, output lengths, tool delays, and instance assignments fixed. The cohort pattern spreads first arrivals within 1 ms. The staggered baseline uses 120 ms. The 1-session control uses one common start time. Later arrivals equal the observed predecessor completion plus its tool delay, so realized transfer volume and completion window can differ between the patterns as batching changes. [Upstream session semantics](https://llmservingsim.ai/docs/workloads/jsonl-format#agentic-format)

We run 1, 4, 16, 64, and 128 sessions in both architectures using three paired seeds. The shared CXL main grid uses 64 GB/s. The bandwidth sensitivity adds 32 and 128 GB/s at 16 and 64 sessions. The trace sensitivity adds 30 ms and 60 ms startup windows at 64 sessions and 64 GB/s. At the 1 ms and 120 ms endpoints of that same configuration, an equalized profile redistributes each seed's total tool-wait time uniformly over its nonterminal calls, to within 1 ns per call. The total wait time, token sequences, and replica assignments are preserved. These 12 extra runs bring the experiment to 96.

The p50/p95/p99 fields use nearest ranks within each run. Figure lines show medians across seeds, and bands or bars show the seed range. The measurement window spans first arrival to last invocation completion. Bandwidth utilization is delivered bytes divided by window length and nominal bandwidth. Device busy time uses the fraction of the window occupied by transfer service, including modeled fixed latency. Memory transfer latency covers issue to completion. A request is outstanding from issue to completion, and waiting from issue to service start. The summary reports read shares by bytes, per-tier traffic, 1 ms peak CXL arrival rate, 10 ms peak post-tool resumes, and HBM prompt prefix hits as the locality metric. CXL transfer percentiles are blank for the HBM-resident control.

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

For 64-session CXL cohorts at 64 GB/s, median call p50/p95/p99 is 266.44/724.04/785.67 ms. Median CXL transfer p50/p95/p99 is 7.60/16.52/22.20 ms. The HBM prefix hit share is 69.4% of prompt tokens.

| Tier | Read bytes | Write bytes | Read share | Bandwidth or logical demand |
|---|---:|---:|---:|---|
| HBM KV, logical | 93.55 GB | 5.27 GB | 94.7% | 54.23 GB/s logical KV demand |
| Host DRAM, explicit | 161 kB | 6.1 kB | 96.4% | Under 0.001% of 256 GB/s |
| Shared CXL, explicit | 80.27 GB | 0 B | 100% | 43.55 GB/s, 68.04% of 64 GB/s |

The shared CXL device has a median peak of 22 outstanding transfers, including up to 21 waiting transfers. Host DRAM has a median peak of one outstanding transfer. The 1 ms CXL peak arrival rate counts tensors made eligible in that interval and can exceed the link's service rate.

![Transfer p99 and bandwidth utilization by CXL bandwidth](results/figures/cxl_sensitivity.png)

*Figure 2. At 64 sessions, increasing CXL bandwidth reduces transfer p99 and the fraction of nominal bandwidth used.*

At 64 sessions, cohort transfer p99 falls from 43.15 to 22.20 to 10.23 ms as CXL capacity increases from 32 to 64 to 128 GB/s. Cohort call p99 falls from 1,045.26 to 785.67 to 689.63 ms. At the highest bandwidth, median CXL transfer p99 is slightly lower for the cohort than for the staggered workload, even though call p99 remains higher. The device queue alone does not determine the serving tail. The full [summary](results/summary.csv) also reports throughput, tier bytes, all percentiles, and locality and arrival statistics.

![CXL queue over the first 400 ms](results/figures/cxl_queue.png)

*Figure 3. Both groups share the same CXL device. The plot shows exact queue changes for seed 17 with 64 sessions and 64 GB/s of CXL bandwidth.*

![Startup window and tool wait sensitivity](results/figures/trace_sensitivity.png)

*Figure 4. Initial arrival spread and tool-wait variability affect different parts of the trace. Each point is a three-seed median, with minimum and maximum shown.*

At 64 sessions and 64 GB/s, the 1, 30, 60, and 120 ms startup windows yield call p99s of 785.67, 793.00, 775.60, and 726.28 ms with variable waits. The 30 ms point challenges the assumption that a modest widening always improves the tail. Equalizing tool waits at the same mean changes the 1 ms endpoint from 785.67 to 783.25 ms and the 120 ms endpoint from 726.28 to 731.21 ms. The median peak post-tool resume count rises from 7 to 10 and 8 to 10, respectively. In this configuration, initial arrival spread has the larger effect on call p99, while the wait distribution changes how later resumes cluster.

## Verification and limitations

The stock upstream quickstart completed two bundled requests on the native installation. The study checks each invocation's identity, tokens, instance, and closed-loop release time against its input. Separate issue and completion streams match by rank, iteration, node, tier, device, operation, size, and arrival for all 85,058 explicit memory transfers. This check conserves transfers and bytes by tier and direction. For CXL, the validator independently checks configured service time and nonoverlapping service on the shared device. The HBM-resident runs produce zero CXL events. All single-session pairs match while changing only the pattern label. Adding the issue recorder preserved the previous 84 runs' request, completion, and KV logs byte for byte. Two complete 96-run executions produced byte-identical summaries, timelines, and raw archives.

An initial run exposed a shared temporary file in the upstream analytical backend's memory configuration loader. Each simulation now uses process-specific files beside its own generated configuration. The reported experiments were regenerated with that fix, and their per-transfer timing checks confirm each run used its intended memory parameters.

The timings describe a profile-driven simulation and analytical CXL model. HBM KV figures are logical demand at scheduled-query-group granularity. Physical HBM traffic and controller timing would require different instrumentation. CXL transfers here stream weights for a fixed pair of decoder blocks. The trace sensitivity applies to the selected 64-session configuration and three seeds. Token lengths and tool delays are seeded synthetic inputs. Follow-up work could test public agent traces, compare CXL placement policies, and calibrate the shared tier against hardware measurements.
