# Reproduce the Track B experiments

Run the commands from the root of the ECSE6320 repository. The archive check rebuilds published metrics with Python alone. The smoke test and full rerun use a local simulator build.

## Verify the published data

Use Python 3.9 or newer to extract the [archived inputs and event logs](results/raw_data.zip), check transfer conservation and timing, and rebuild the published CSV files.

```bash
study=track-b-projects
work=$(mktemp -d)
python3 -m zipfile -e "$study/results/raw_data.zip" "$work/raw"
python3 "$study/scripts/analyze.py" "$work/raw" "$work/check"
cmp "$study/results/summary.csv" "$work/check/summary.csv"
cmp "$study/results/queue_timeline.csv" "$work/check/queue_timeline.csv"
```

The analyzer prints `Verified 96 runs, 17,136 calls, and 85,058 matched memory transfers.` Both `cmp` commands succeed silently when the CSV files match.

## Build the simulator

The native build requires x86-64 Linux, Git, a C++17 compiler, zlib development headers, Python 3 with `venv`, and internet access. Setup pins [LLMServingSim d6f3a69](https://github.com/casys-kaist/LLMServingSim/commit/d6f3a690a763fe5eaa01948f2b9bd72fa5db14e5) and its submodules, applies the study patches, provisions Python 3.12.16 and Protobuf 3.21.12, and builds ASTRA-Sim. The experiments use the bundled GPU profile.

```bash
study=track-b-projects
mkdir -p .llmservingsim
work=$(mktemp -d "$PWD/.llmservingsim/reproduce.XXXXXX")
bash "$study/scripts/setup.sh" "$work"
python="$work/venv/bin/python"
```

Run either of the following blocks in the same Bash session as the build.

## Run the eight-case smoke test

```bash
"$python" "$study/scripts/study.py" --deployment "$work" --output "$work/pilot" --jobs 2 --pilot
"$python" "$study/scripts/analyze.py" "$work/pilot" "$work/pilot-results"
```

The analyzer reports eight verified runs and writes `$work/pilot-results/summary.csv`.

## Rerun all 96 simulations

```bash
"$python" "$study/scripts/study.py" --deployment "$work" --output "$work/runs" --jobs 8
"$python" "$study/scripts/analyze.py" "$work/runs" "$work/results"
"$python" "$study/scripts/plot.py" "$work/results"
cmp "$study/results/summary.csv" "$work/results/summary.csv"
cmp "$study/results/queue_timeline.csv" "$work/results/queue_timeline.csv"
```

Reduce `--jobs` on hosts with fewer cores or less memory. Both `cmp` commands succeed silently when the reproduced CSVs match. The generated figures are in `$work/results/figures/`.
