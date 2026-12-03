# CosmosAlpha reproduction — run tag 001 (2026-12-02/03)

Data: Zenodo 10.5281/zenodo.23857833 (snapshot cosmosalpha-zenodo-23857833, sha256 0300f42f…e0c3)
Split (paper): train 2010-04-01~2019-05-31 / valid 2019-06-01~2020-12-31 / test 2021-01-01~2025-12-31
LLM: DeepSeek `deepseek-flash` via API, temperature 0, repo default config, Graph, 100 expansion attempts, 4 workers
Code: CosmosAlpha @ 237f0a5, Python 3.12.14, qlib 0.9.7, lightgbm 4.7.0

| Universe | Factors | IC | ICIR | RankIC | RankICIR | ARR % | IR | MDD % | Mining min | LGBM min |
|---|---|---|---|---|---|---|---|---|---|---|
| CSI300 (ours)  | 94  | 0.0299 | 0.3154 | 0.0473 | 0.5378 | 6.58  | 0.4093 | -27.81 | 70.0 | 7.6 |
| CSI300 (paper Table 1, Graph)  | ~150 | 0.0324 | 0.3441 | 0.0494 | 0.5670 | 8.44 | 0.5332 | -25.07 | | |
| CSI300 (paper 3-run mean ± std) | | 0.0326±0.0010 | 0.3467±0.0175 | 0.0501±0.0012 | 0.5699±0.0199 | 8.45±0.40 | 0.5398±0.0059 | -25.10±0.89 | | |
| CSI500 (ours)  | 147 | 0.0353 | 0.4011 | 0.0644 | 0.7874 | 9.42  | 0.49 | -33.31 | 75.5 | 10.8 |
| CSI500 (paper Table 2, Graph)  | ~150 | 0.0360 | 0.3997 | 0.0627 | 0.7562 | 13.01 | 0.6689 | -26.42 | | |
| CSI1000 (ours, not in paper) | 103 | 0.0410 | 0.4589 | 0.0712 | 0.8099 | 18.64 | 0.84 | -42.63 | 63.1 | 11.1 |

Run directories: C:\Users\Administrator\cosmosalpha-runs\{graph,lgbm}-{csi300,csi500,csi1000}-001
Logs: C:\Users\Administrator\cosmosalpha-runs\logs
