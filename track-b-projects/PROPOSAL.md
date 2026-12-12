# Project Proposal

**Research question.** At matched average memory demand, how do concentrated resumes of concurrent LLM agent sessions change the p99 latency of requests to local HBM and a remote memory tier?

**Motivation.** Agent sessions alternate between generation and tool execution and often keep KV state across turns. Resuming several sessions close together can temporarily exceed memory service capacity. Session-level workload observations motivate this pattern. [Yuan et al., Agentic AI Workload Characteristics](https://arxiv.org/abs/2605.26297)

**Design and baseline.** Generate synthetic per-session decode traces with growing KV context and a fixed remote placement fraction. Establish a staggered baseline by spreading session resume phases across most of each period. Replay the exact same requests with phases compressed into a short window. Sample multiple seeds and sweep concurrency, remote bandwidth, and the width of the resume window.

**Expected contribution.** Quantify a phase-only effect on memory tail latency with a paired experiment. Identify a regime in which aligning sessions raises p99 despite spare average capacity and a regime in which sustained capacity pressure limits the benefit of dispersing resumes.

**Metrics.** Measure p50, p95, and p99 request latency, offered and delivered bandwidth, tier utilization, read and write bytes, KV prefix reuse, peak queue depth, and peak outstanding requests. Check a single-session negative control and verify request identity and byte conservation in each pair.

**Scope and risks.** The model covers decode-side KV memory traffic with FIFO service and open-loop replay. Fixed periods and idealized placement isolate phase alignment, while limiting how directly the magnitudes transfer to production workloads. The main outputs are reproducible trace synthesis, paired measurements, and figures. Production traces and hardware calibration are follow-up work.
