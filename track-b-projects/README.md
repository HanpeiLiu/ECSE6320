# Session Resume Bursts and Memory Tail Latency

ECSE 4320/6320 Track B, Topic 1. This project measures how aligned LLM agent resumes affect request-level tail latency in a trace-driven, two-tier memory model.

The main study uses **LLMServingSim 2.0 and ASTRA-Sim** to replay closed-loop agent sessions on two GPU replicas with optional shared CXL memory. It includes a native deployment, modified simulator, 96 validated runs, hardware and trace sensitivity experiments, raw data, and a report. [Study entry point](serving-study/README.md) · [Report](serving-study/REPORT.md)

## Earlier open-loop model

At 64 sessions and 64 GB/s of remote bandwidth, aligned resumes raised the median remote p99 from **0.304 ms** to **19.571 ms** across five paired seeds. Both cases offered **41.03 GB/s** to the remote tier. The [report](REPORT.md) covers 160 replays across up to 128 sessions, including the negative control and the bandwidth regimes in which both cases accumulate backlog.

### Reproduce the open-loop model

The simulator and correctness checks use Python 3.9 or newer and the standard library. Matplotlib is used for figures. The supplied results were generated with Python 3.9.25 on x86-64 Rocky Linux.

```bash
cd track-b-projects
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python validate.py --results results
.venv/bin/python run.py --output reproduced
.venv/bin/python validate.py --results reproduced
.venv/bin/python plot.py reproduced
```

Use a new output directory for each run. Pass `--config path/to/config.json` to change the experiment grid. Seeds determine trace composition and session phases. Repeated runs of the default configuration produced byte-identical CSV and compressed replay files on the reference system.

### Open-loop deliverables

| Requirement | Evidence |
|---|---|
| Proposal | [Research question, baseline, scope, risks, and planned metrics](PROPOSAL.md) |
| Related work and assumptions | [Report](REPORT.md) |
| Trace generation, replay, and correctness checks | [Model](model.py), [experiment runner](run.py), and [validation checks](validate.py) |
| Baseline, evaluation, and sensitivity analysis | [Experiment configuration](config/experiment.json), [per-tier run results](results/runs.csv), and [figures](results/figures) |
| Reproduction | Commands above, [effective configuration](results/config.json), [plotting script](plot.py), and request-level logs for the [aligned](results/reference_aligned.csv.gz) and [staggered](results/reference_staggered.csv.gz) reference runs |
| AI use | [Disclosure](AI_USE.md) |

The request logs cover seed 17, 64 sessions, and 64 GB/s remote capacity. They contain arrival, FIFO service start, transfer end, and completion in integer nanoseconds. The [queue timeline](results/queue_timeline.csv) records every queue change during turn 10 of those runs. The summary table reports decimal GB/s and latency in microseconds. `uncompleted_bytes` is the offered volume whose requests complete after the 300 ms observation window. `drain_us` measures the additional time needed to complete the last request. `prefix_reread_bytes` counts bytes from a session's immediately preceding KV prefix under the model's static placement assumption.
