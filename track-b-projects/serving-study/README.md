# Reproduce the LLMServingSim 2.0 Study

Run commands from the ECSE6320 repository root. The [report](REPORT.md) describes the architecture, baselines, results, and model limits.

## Verify the published data

This path extracts the supplied event logs, checks transfer conservation and timing, and rebuilds the metrics with stock Python 3.9 or newer.

```bash
study=track-b-projects/serving-study
work=$(mktemp -d)
for archive in "$study"/results/raw_*.zip; do
    python3 -m zipfile -e "$archive" "$work/raw"
done
python3 "$study/analyze.py" "$work/raw" "$work/check"
cmp "$study/results/summary.csv" "$work/check/summary.csv"
cmp "$study/results/queue_timeline.csv" "$work/check/queue_timeline.csv"
```

Expected output includes `Verified 96 runs, 17,136 calls, and 85,058 matched memory transfers.` Both `cmp` commands succeed silently.

## Rerun all 96 simulations

The native build requires x86-64 Linux, Git, a C++17 compiler, zlib development headers, Python 3 with `venv`, and internet access. The setup pins [LLMServingSim d6f3a69](https://github.com/casys-kaist/LLMServingSim/commit/d6f3a690a763fe5eaa01948f2b9bd72fa5db14e5) and its submodules, applies the study patches, provisions Python 3.12.16 and Protobuf 3.21.12, and builds ASTRA-Sim. The run uses the bundled GPU profile.

```bash
study=track-b-projects/serving-study
mkdir -p .llmservingsim
work=$(mktemp -d "$PWD/.llmservingsim/reproduce.XXXXXX")
bash "$study/setup.sh" "$work"
python="$work/venv/bin/python"
"$python" "$study/study.py" --deployment "$work" --output "$work/runs" --jobs 8
"$python" "$study/analyze.py" "$work/runs" "$work/results"
"$python" "$study/plot.py" "$work/results"
cmp "$study/results/summary.csv" "$work/results/summary.csv"
cmp "$study/results/queue_timeline.csv" "$work/results/queue_timeline.csv"
```

The generated figures are in `$work/results/figures/`. Reduce `--jobs` on hosts with fewer cores or less memory. For an eight-run smoke test, add `--pilot` to `study.py` and run the analyzer on that output.

## Data and code

- [Proposal](PROPOSAL.md) · [Experiment settings](config.json) · [Simulator patches](patches) · [Python dependencies](requirements.txt)
- [Run metrics](results/summary.csv) · [Queue timeline](results/queue_timeline.csv) · [Figures](results/figures)
- Raw logs for [HBM](results/raw_hbm.zip), [CXL 32 GB/s](results/raw_cxl32.zip), [CXL 64 GB/s](results/raw_cxl64.zip), and [CXL 128 GB/s](results/raw_cxl128.zip)
- [AI use disclosure](../AI_USE.md)

The archives contain workload and hardware inputs, per-call latency, matched memory issue and completion events, and per-batch logical HBM KV demand. The metric definitions and validation checks are in the [method](REPORT.md#method) and [verification](REPORT.md#verification-and-limitations) sections.
