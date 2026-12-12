# Track B: LLMServingSim 2.0 Study

The [report](REPORT.md) presents the closed-loop agent serving experiment. The [proposal](PROPOSAL.md) defines the research question, comparison, and metrics. The parent directory also contains the earlier open-loop FIFO study.

## Native deployment

The verified deployment uses x86-64 Linux, GCC 11.5, Python 3.12.16, CMake 4.5.1, Protobuf 3.21.12 for the backend, and the bundled RTX PRO 6000 profile for Llama-3.1-8B. The setup needs Git, a C++17 compiler, zlib development headers, and Python 3 with venv support. Internet access is used to fetch the pinned upstream, submodules, and dependencies.

From the ECSE6320 workspace root:

```bash
bash track-b-projects/serving-study/setup.sh
.llmservingsim/venv/bin/python track-b-projects/serving-study/study.py \
    --output .llmservingsim/reproduced-study --jobs 8
.llmservingsim/venv/bin/python track-b-projects/serving-study/analyze.py \
    .llmservingsim/reproduced-study .llmservingsim/reproduced-results
.llmservingsim/venv/bin/python track-b-projects/serving-study/plot.py \
    .llmservingsim/reproduced-results
```

The run directory must be new. Add `--pilot` to run the eight-case smoke grid. The full grid includes 96 runs. The setup pins [upstream revision d6f3a69](https://github.com/casys-kaist/LLMServingSim/commit/d6f3a690a763fe5eaa01948f2b9bd72fa5db14e5) and its submodules. Its patches provide fixed session-to-replica placement, optional memory issue and completion logs, and process-local memory configuration files. The C++ code uses ASTRA-Sim's analytical memory and network backend. The model uses pre-profiled operator tables. [Upstream quickstart](https://llmservingsim.ai/docs/getting-started/quickstart)

## Deliverables

| Requirement | Location |
|---|---|
| Proposal and related work | [PROPOSAL.md](PROPOSAL.md), [REPORT.md](REPORT.md) |
| Trace provenance, assumptions, and controlled concurrency | Seeded generator, 1–128 sessions, and workload parameters. [study.py](study.py) · [config.json](config.json) · [Method](REPORT.md#method) |
| Memory replay, timing, and conservation | Reproducible ASTRA-Sim patches and validator matching independent issue and completion records. [patches](patches) · [analyze.py](analyze.py) · [Verification](REPORT.md#verification-and-limitations) |
| Simple baseline and negative control | Staggered synthetic starts, all-HBM architecture control, and single-session phase invariant. [Method](REPORT.md#method) · [Verification](REPORT.md#verification-and-limitations) |
| Metrics and plots | Per-tier traffic and read share, bandwidth utilization, outstanding transfers, locality, bursts, and p50/p95/p99. [summary.csv](results/summary.csv) · [figures](results/figures) |
| Trace and bandwidth sensitivity | Startup windows, equal-mean tool-wait distributions, and CXL bandwidth. [Results](REPORT.md#results) · [trace sensitivity figure](results/figures/trace_sensitivity.png) |
| Deployment and reproducibility | [setup.sh](setup.sh) · [requirements.txt](requirements.txt) · [plot.py](plot.py) |
| Complete request, device-event, and batch logs | [HBM](results/raw_hbm.zip), [CXL 32 GB/s](results/raw_cxl32.zip), [CXL 64 GB/s](results/raw_cxl64.zip), [CXL 128 GB/s](results/raw_cxl128.zip) |
| AI use | [Disclosure](../AI_USE.md) |

The raw archives use identical work-unit paths so they can be extracted into one directory and passed to `analyze.py`. Each archive covers one architecture. Shared inputs and case manifests have identical content across archives. A request row is one LLM invocation. Each explicit ASTRA-Sim memory transfer has an issue row and a completion row. HBM KV rows report logical tensor bytes from scheduled batches.
