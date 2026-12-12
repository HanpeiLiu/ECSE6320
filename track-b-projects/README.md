# Agentic LLM Memory and I/O

ECSE 4320/6320 Track B, Topic 1. This LLMServingSim 2.0 study tests how session startup timing and shared CXL bandwidth affect tail latency across 96 runs.

[Report (PDF)](report.pdf) · [Proposal (PDF)](proposal.pdf) · [LaTeX sources](temp/) · [Figures](results/figures) · [AI use disclosure](AI_USE.md)

## Edit and compile in Overleaf

Upload the contents of [`temp/`](temp/) to a blank Overleaf project, keeping the `figures/` folder. Set the compiler to pdfLaTeX and choose `proposal.tex` or `report.tex` as the main document. The two proposal diagrams also have editable draw.io sources in `figures/`.

## Verify the published data

Run the commands from the ECSE6320 repository root. They extract the event logs, check transfer conservation and timing, and rebuild the metrics with stock Python 3.9 or newer.

```bash
study=track-b-projects
work=$(mktemp -d)
python3 -m zipfile -e "$study/results/raw_data.zip" "$work/raw"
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
- [Raw inputs and logs for all 96 runs](results/raw_data.zip)

The archive contains workload and hardware inputs, per-call latency, matched memory issue and completion events, and per-batch logical HBM KV demand. See the Method and Verification sections of the [report](report.pdf) for metric definitions and validation checks.
