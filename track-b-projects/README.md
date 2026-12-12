# Agentic LLM Memory and I/O

ECSE 4320/6320 Track B, Topic 1. This LLMServingSim 2.0 study tests how session startup timing and shared CXL bandwidth affect tail latency across 96 runs.

[Report (PDF)](report.pdf) · [Proposal (PDF)](proposal.pdf) · [Figures](results/figures) · [AI use disclosure](AI_USE.md)

## Main findings

At 64 sessions and 64 GB/s CXL, a 1 ms startup window raised call p99 from 726.28 to 785.67 ms compared with a 120 ms staggered start. The cohort's CXL transfer p99 fell from 43.15 to 10.23 ms as CXL bandwidth increased from 32 to 128 GB/s. These measurements use synthetic four-turn sessions and two GPU replicas with fixed weight placement.

## Experiments and results

| Runs | Comparison | Results |
| ---: | --- | --- |
| 60 | 1, 4, 16, 64, and 128 sessions. HBM-resident or 64 GB/s CXL. Startup windows of 1 and 120 ms. | [Call p99 by concurrency](results/figures/serving_tail.png) |
| 24 | 16 and 64 sessions with additional CXL bandwidths of 32 and 128 GB/s. Both startup windows. | [CXL transfer p99 and utilization](results/figures/cxl_sensitivity.png) |
| 12 | 64 sessions at 64 GB/s CXL with 30 and 60 ms startup windows or equalized tool waits at the 1 and 120 ms endpoints. | [Call p99 and post-tool resumes](results/figures/trace_sensitivity.png) |

Each condition uses three seeds. The [per-run summary](results/summary.csv) includes latency percentiles, throughput, and traffic by tier. The [CXL queue plot](results/figures/cxl_queue.png) uses the [queue timeline](results/queue_timeline.csv) to show the first 400 ms for both startup patterns at seed 17.

## Reproduce the results

The [reproducibility guide](REPRODUCIBILITY.md) covers verification from archived logs, an eight-run smoke test, and a full rerun of all 96 simulations.

## Project layout

| Top-level entry | Contents |
| --- | --- |
| `README.md` | Project overview, main findings, and result index. |
| [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) | Instructions to verify archived results, build the simulator, and run the experiments. |
| [`proposal.pdf`](proposal.pdf) | Research question, planned methodology, and scope. |
| [`report.pdf`](report.pdf) | Architecture, experiment design, results, verification, and conclusions. |
| [`AI_USE.md`](AI_USE.md) | AI use disclosure and verification status. |
| [`config/`](config/) | Experiment settings for hardware, workloads, and the parameter sweep. |
| [`patches/`](patches/) | Changes applied to the pinned simulator and its backend. |
| [`scripts/`](scripts/) | Setup, simulation, validation, and plotting scripts with dependencies. |
| [`results/`](results/) | Raw inputs and logs, per-run metrics, queue timeline, and figures. |
