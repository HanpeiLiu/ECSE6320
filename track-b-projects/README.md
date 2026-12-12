# Agentic LLM Memory and I/O

ECSE 4320/6320 Track B, Topic 1. This LLMServingSim 2.0 study tests how session startup timing and shared CXL bandwidth affect tail latency across 96 runs.

[Report](docs/REPORT.md) · [Proposal](docs/PROPOSAL.md) · [Figures](results/figures) · [AI use disclosure](docs/AI_USE.md)

Run the commands below from the ECSE6320 repository root.

## Verify the published data

This path extracts the supplied event logs, checks transfer conservation and timing, and rebuilds the metrics with stock Python 3.9 or newer.

```bash
study=track-b-projects
work=$(mktemp -d)
for archive in "$study"/results/raw_*.zip; do
    python3 -m zipfile -e "$archive" "$work/raw"
done
python3 "$study/scripts/analyze.py" "$work/raw" "$work/check"
cmp "$study/results/summary.csv" "$work/check/summary.csv"
cmp "$study/results/queue_timeline.csv" "$work/check/queue_timeline.csv"
```

Expected output includes `Verified 96 runs, 17,136 calls, and 85,058 matched memory transfers.` Both `cmp` commands succeed silently.

## Rerun all 96 simulations

The native build requires x86-64 Linux, Git, a C++17 compiler, zlib development headers, Python 3 with `venv`, and internet access. The setup pins [LLMServingSim d6f3a69](https://github.com/casys-kaist/LLMServingSim/commit/d6f3a690a763fe5eaa01948f2b9bd72fa5db14e5) and its submodules, applies the study patches, provisions Python 3.12.16 and Protobuf 3.21.12, and builds ASTRA-Sim. The run uses the bundled GPU profile.

```bash
study=track-b-projects
mkdir -p .llmservingsim
work=$(mktemp -d "$PWD/.llmservingsim/reproduce.XXXXXX")
bash "$study/scripts/setup.sh" "$work"
python="$work/venv/bin/python"
"$python" "$study/scripts/study.py" --deployment "$work" --output "$work/runs" --jobs 8
"$python" "$study/scripts/analyze.py" "$work/runs" "$work/results"
"$python" "$study/scripts/plot.py" "$work/results"
cmp "$study/results/summary.csv" "$work/results/summary.csv"
cmp "$study/results/queue_timeline.csv" "$work/results/queue_timeline.csv"
```

The generated figures are in `$work/results/figures/`. Reduce `--jobs` on hosts with fewer cores or less memory. For an eight-run smoke test, add `--pilot` to `study.py` and run the analyzer on that output.

## Data and code

- [Experiment settings](config/experiment.json) · [Scripts and dependencies](scripts) · [Simulator patches](patches)
- [Run metrics](results/summary.csv) · [Queue timeline](results/queue_timeline.csv) · [Figures](results/figures)
- Raw logs for [HBM](results/raw_hbm.zip), [CXL 32 GB/s](results/raw_cxl32.zip), [CXL 64 GB/s](results/raw_cxl64.zip), and [CXL 128 GB/s](results/raw_cxl128.zip)

The archives contain workload and hardware inputs, per-call latency, matched memory issue and completion events, and per-batch logical HBM KV demand. See the report for [metric definitions](docs/REPORT.md#method) and [validation checks](docs/REPORT.md#verification-and-limitations).
