# CosmosAlpha reproduction — run tag 001 (2026-12-02/03)

A full record of our reproduction of the CosmosAlpha paper (arXiv:2611.04555) with the Graph architecture on CSI300, CSI500 and CSI1000. It also includes the Agent trajectory defect analysis.

- Results table vs the paper: [results.md](results.md)
- Agent trajectory defect analysis (Chinese): [agent_trajectory_analysis.md](agent_trajectory_analysis.md)

## Setup

| Item | Value |
|---|---|
| Code | CosmosAlpha @ `237f0a5` (framework source unmodified) |
| Python | 3.12.14 (uv venv). Exact packages in `/requirements.lock.txt` |
| Key packages | qlib 0.9.7, lightgbm 4.7.0 |
| Data | Zenodo 10.5281/zenodo.23857833 (paper's data). Snapshot id `cosmosalpha-zenodo-23857833`; manifest in `data/` |
| Split (paper) | train 2010-04-01~2019-05-31 / valid 2019-06-01~2020-12-31 / test 2021-01-01~2025-12-31 |
| LLM | DeepSeek `deepseek-flash` via OpenAI-compatible API, temperature 0, repo default prompts (`builtin:v2`) |
| Search | Graph, cold start with 2 seeds, 4 parents/round, 100 expansion attempts, 4 workers |
| Hardware/OS | Windows 11, run storage on NTFS (C:). The repo drive is exFAT, which breaks the storage layer's hard links |

## Layout

```
configs/    The exact configs used (copies of configs/*.local.toml; only paths and universe differ from the repo defaults)
data/       SNAPSHOT.json + FILES.sha256 (sha256 of every qlib bin file) + zenodo-record.json
tools/      build_snapshot_manifest.py, run_queue.ps1 (the sequential mining→LightGBM queue that produced these runs), env.ps1
logs/       stderr logs and stdout JSON summaries of every run + queue.txt (start/end times)
runs/       Run stores (see below)
analysis/   Scripts and output (traj.json) behind agent_trajectory_analysis.md
```

### What is in `runs/` (and what is not)

- `graph-{u}-001/`: everything the run wrote except `artifacts/`.
  - `objects/` (JSON): every hypothesis, design, proposal, validation report, LLM call record, prompt render, graph snapshot, expansion attempt and selector audit.
  - `graph/*.csv`, `factor_library/`, `workflow.sqlite3`, `factor-library.sqlite3`, `cycles/`, `_names/`.
- `graph-*/artifacts/` is **not committed** (3–8 GB per run). It holds content-addressed blobs: market/exposure/mask data copies and per-factor value matrices. All of these can be regenerated from the data snapshot and the factor expressions.
- `lgbm-{u}-001/`: objects plus the artifacts under 10 MB: booster (model text), training curve, predictions, daily signal metrics, Qlib portfolio report/positions, mask reasons. Not committed: the market/exposure data copies and forward returns (regenerable).
- The data itself (`data/snapshots/...`, ~26 GB unpacked; Zenodo `data.zip`, 512 MB) is not committed. Download it from Zenodo and check it against `data/FILES.sha256`.
- `.env` (API key) is never committed. `tools/env.ps1` only loads `.env`.

## Reproduce

```powershell
uv venv --python 3.12; uv pip install -r requirements.lock.txt; uv pip install -e .
# put the Zenodo data under data/snapshots/cosmosalpha-zenodo-23857833/{qlib_bin,qlib_exposure_bin,qlib_mask_bin}
# copy experiments/repro-001/configs/*.toml to configs/*.local.toml, adjust storage root
# .env: COSMOSALPHA_LLM_API_KEY=...
. .\.env.ps1
powershell -File experiments\repro-001\tools\run_queue.ps1 -Tag 002
```

Results with an LLM API are not bit-reproducible even at temperature 0. The paper reports a 3-run mean ± std; this folder holds a single run per universe.
