# Proposal: Agent Session Cohorts on a Shared CXL Tier

Can the start-time concentration of tool-using agent sessions increase serving tail latency after continuous batching and tool dependencies are modeled? How much of the effect is attributable to sharing an off-device memory tier?

Use KAIST LLMServingSim 2.0 with two profiled Llama-3.1-8B replicas, private accelerator memory, and a shared CXL device. Compare an HBM-resident configuration with one that streams the weights of two decoder blocks from CXL. Independently compare narrow and staggered startup windows for the same session chains. Fix each session to one replica, preserve prompt and generation tokens and tool delays, and let the simulator determine later call arrivals from actual predecessor completions.

Sweep session count, CXL bandwidth, and startup-window width. Compare variable and equalized tool waits at matched mean duration. Measure LLM call and session latency, decode throughput, prefix reuse, tier traffic, read/write mix, bandwidth utilization, outstanding memory transfers, and queue depth. Match issue and completion records and verify transfer times against the selected bandwidth. A single-session comparison serves as a negative control.

The contributions are a reproducible front-end workload and a passive trace of shared-memory transfers, plus a factorial comparison of session timing and memory organization. Synthetic workload parameters and analytical CXL timing limit the transferability of absolute latency values. The experiment reports those assumptions along with the behavior observed under each configuration.
