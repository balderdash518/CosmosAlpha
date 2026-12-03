# CosmosAlpha Agent 轨迹缺陷分析（run tag 001）

数据来源：`C:\Users\Administrator\cosmosalpha-runs\graph-{csi300,csi500,csi1000}-001` 下的 `objects/`（graph_expansion_attempt、factor_proposal、validation_report、graph_snapshot、research_hypothesis、llm_call_record）、`graph/candidate_outcomes.csv`。
设置：Graph 架构，每个 universe 跑 1 次，100 次扩展尝试，DeepSeek `deepseek-flash`，temperature 0，代码版本 @237f0a5。
注意：每个 universe 只跑了 1 次，下面的比例是这一次轨迹里的实际数，不是多次运行的统计量。

---

## 0. 结论速览

| 指标 | CSI300 | CSI500 | CSI1000 |
|---|---|---|---|
| 零子节点尝试（死胡同）/100 | **48** | 18 | **42** |
| 其中由框架 bug/误判造成 | **48（100%）** | 17（94%） | **41（98%）** |
| 因 RankIC 太弱而没有子节点 | 0 | 0 | 0 |
| 含 `free_turn` 的节点占比 | 97% | 95% | 94% |
| 来自同一个种子根的节点占比 | 70/90 | **141/146** | 74/100 |
| 新因子与已有因子的最大 \|corr\| 中位数 | 0.76 | 0.60 | **0.83** |
| 子代 \|RankIC\| 超过父代的比例 | 52% | 56% | 52% |
| 前/中/后 1/3 节点的平均 \|RankIC\| | .043/.036/.041 | .027/.026/.033 | .049/.055/.050 |

**核心判断：**

- **死胡同几乎全部是"假死"。** 这些尝试走不下去，并不是 Agent 的想法不行。原因是框架的 3 个确定性缺陷：
  - 科学计数法常数会让整轮 4 个尝试一起失败；
  - 配置里写的深度上限 15 没有生效，实际按 8 执行；
  - `mul(x, -1)` 里的 `-1` 被误判成"负窗口 / 未来数据"。
- **趋向性很强。**
  - 字段：几乎所有节点都带 `free_turn`。
  - 机制：几乎所有假设都围绕"换手 × 反转 / VWAP 偏离"。
  - 谱系：一个种子根占了绝大多数节点。
  - 新因子与已有因子高度相关。
- **整体提升不明显。**
  - 最好的因子在前几轮就已出现，之后没有上升趋势。
  - 子代胜过父代的概率接近抛硬币。
  - 挖掘阶段的 "OOS" 指标其实是样本内数据切段，没有提供任何真实的样本外反馈。

---

## 1. Agent 是否走了死胡同？

### 1.1 现象

- 零子节点尝试：48 / 18 / 42 次；零 fertility 尝试：81 / 79 / 87 次。
- 把每次零子节点尝试的 `outcome_codes` 归因后，结果如下：

| 原因 | CSI300 | CSI500 | CSI1000 |
|---|---|---|---|
| `UNEXPECTED_ATTEMPT_FAILURE`（科学计数法 barrier bug） | 36 | 10 | 32 |
| 校验器误拒（深度 8 / `-1` 字面量） | 9 | 7 | 9 |
| 其它（LLM 失败、评估失败与误拒混合） | 3 | 1 | 1 |
| **纯粹因信号弱（\|RankIC\|<0.02）** | **0** | **0** | **0** |

也就是说：**Agent 提出的表达式只要能通过校验和计算，就从来没有出现过"整次尝试 0 产出"。** 死胡同全部是框架制造的。

### 1.2 根因 A：科学计数法常数导致整轮 4 个尝试全部失败

- 位置：`src/cosmosalpha/factors/expression.py`
  - 第 61 行：`_NUMBER_PATTERN = r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?"`，不支持指数。
  - 第 858–863 行：`_format_number` 对非整数浮点数直接 `return repr(value)`，所以 `0.000001` 会被规范化成 `"1e-06"`。
- 这个规范化串之后在 `pipeline/graph/identity.py:111`（`GraphDuplicateKey.from_factor_spec`）被重新 `parse_expression`，于是抛出异常。
- 异常发生在 `pipeline/graph/controller.py:404-507` 的 `_BatchDuplicateCoordinator._compute()` 里，而这是本轮 4 个并行尝试共享的去重屏障。`self._error` 被设置后，每个尝试都 `raise self._error`。最终它们被归类成 `UNEXPECTED_ATTEMPT_FAILURE`，失败信息以 null 落盘。
- 实例：CSI1000 的 Agent 写出了 `div(sub(close,vwap), add(sub(high,low), 0.000001))`。这是很正常的"防除零"写法。
- 影响：失败轮次与"本轮存在 e 计数法候选"的轮次 **100% 重合**：
  - CSI300：9 轮 / 36 次尝试
  - CSI500：3 轮 / 10 次
  - CSI1000：8 轮 / 32 次
- 实例：CSI300 父节点 `e876ae48`。它被选中 5 次，用光了 `max_expansions_per_node=5` 的配额，0 个子节点：
  - round 14：`FUTURE_DATA_ACCESS ×2`（见根因 C 的误判）
  - round 15、16、18、19：全部是 `UNEXPECTED_ATTEMPT_FAILURE`，也就是被同轮的其它候选连坐
  - 这个父节点 |RankIC|=0.052，本身质量不差，却被框架"判了死刑"。

### 1.3 根因 B：配置的深度上限 15 没有生效，实际按 8 执行

- `configs/graph_experiment.toml` 写的是 `max_expression_depth = 15`（与论文一致）。
  - 但全仓库除了 `core/config.py` 做类型校验外，**没有任何地方读取它**。
  - `pipeline/runtime.py:1785` 构造 `CosmosAlphaLoop(...)` 时没有传 `expression_max_depth`，于是落到 `pipeline/loop.py:464` 的默认值 **8**。
  - 这个 8 同时会写进给表达式 Agent 的 `ExpressionConstraints`（`loop.py:1434`）。
- 影响：校验报告里的 `COMPLEXITY_EXCEEDED` 分别是 35 / 18 / 21 次。
  - 提案的括号嵌套深度最大只有 11 / 10 / 12，**全部在配置的 15 以内**。
- 实例（CSI500，被判 `COMPLEXITY_EXCEEDED`）：
  `mul(-1, mul(mul(rank(sub(div(close, vwap), 1)), div(add(rank(decay_linear(free_turn, 5)), rank(decay_linear(div(sub(high, low), close), 5))), 2)), add(0.5, mul(0.5, rank(volume)))))`
  这是一个很普通的三因子组合，按论文设置本应进入评估。

### 1.4 根因 C：`-1` 标量被误判为"负窗口 / 未来数据"

- 位置：`expression.py:1015-1017`，规则是对 **所有** 整数字面量做检查：只要 `< 0` 就返回 `FUTURE_DATA_ACCESS: negative windows are forbidden`，不区分这个数是不是窗口参数。
- 统计：
  - 提案中含负整数字面量的分别为 12 / 15 / 18 个，与 `FUTURE_DATA_ACCESS` 的次数 12 / 15 / 18 **完全一致**。
  - 其中出现在窗口参数位置的是 **0 个**，即 100% 误判。
- 实例：
  - CSI500：`rank(decay_linear(mul(corr(sub(high,low),free_turn,20),-1),10))`
  - CSI1000：`mul(mul(rank(decay_linear(mul(div(sub(close,low),sub(high,low)),free_turn),5)),sigmoid(ts_zscore(div(volume,vwap),5))),-1)`
  - 两者都只是"取反"，写成 `-1.0` 就能通过，写成 `-1` 就被拒。

### 1.5 根因 D：表达式修复（repair）实际被关闭

- 配置写了 `max_validation_repair_attempts = 2`，但 `runtime.py` 同样没有传给 loop，loop 默认值是 0（`loop.py:460`）。
- 修复循环的条件 `len(proposal_attempt_refs) <= self._max_validation_repair_attempts` 是 `1 <= 0`，恒为假。
- 另外，`_REPAIRABLE_VALIDATION_CODES`（`loop.py:125`）里本来也不包含 `COMPLEXITY_EXCEEDED` 和 `FUTURE_DATA_ACCESS`。
- 结果：无效表达式 47 / 34 / 40 个，graph 路径上的修复调用是 0 / 1 / 1 次。一个"把 `-1` 改成 `-1.0`"就能救回的表达式，直接被丢掉了。

### 1.6 次生问题：死父节点反复占用预算

- 框架错误造成的失败也计入 `max_expansions_per_node`。前面的 `e876ae48` 就是这样，5 次配额全耗在 bug 上。
- 落在"最终 0 产出父节点"上的尝试有 34 / 4 / 47 次。
- `graph_factor_design.yaml` 规定设计 Agent 只能看到当前父节点（"Do not use a full factor library or unrelated historical factors"）。我没有找到任何字段把该父节点此前的失败子代或失败原因带回给设计 Agent。

---

## 2. 分析是否存在趋向性？

**结论：存在，而且非常强。主要体现在字段、机制、谱系、相关性四个层面。**

### 2.1 字段 / 机制单一

**最终节点中各字段的出现比例：**

| 字段 | CSI300 | CSI500 | CSI1000 |
|---|---|---|---|
| free_turn | 97% | 95% | 94% |
| close | 100% | 73% | 100% |
| vwap | 70% | 63% | 91% |
| turn | 1% | 3% | 6% |
| open | 13% | **0%** | **0%** |
| volume | 14% | 17% | 8% |
| returns | 12% | 22% | 6% |

**假设文本关键词（每个 universe 102 个假设）：**

| 关键词 | 出现比例 |
|---|---|
| turnover | 98–99% |
| liquidity | 76–80% |
| vwap | 58–90% |
| reversal | 41–61% |
| momentum | 2–4% |
| trend | 0–2% |
| industry | 0–2% |

**典型表达式：** 三个 universe 的 top 因子几乎都是同一骨架，即"(close−vwap)/(high−low) 的衰减 × free_turn 的排序"。例如：

- CSI300 top1：`rank(mul(decay_linear(div(sub(close, vwap), sub(high, low)), 5), add(0.5, rank(free_turn))))`
- CSI1000 top1：`mul(add(rank(decay_linear(div(sub(close, vwap), sub(high, low)), 5)), rank(free_turn)), -0.5)`
- CSI500 top3：`mul(sub(rank(decay_linear(div(sub(close, vwap), sub(high, low)), 5)), 0.5), mul(0.5, add(ts_rank(free_turn, 5), ts_rank(volume, 5))))`

### 2.2 谱系单一（冷启动只有 2 个种子）

- `initial_node_count = 2`。最终最大谱系占比：CSI300 70/90、**CSI500 141/146**、CSI1000 74/100。
- CSI500 的根 `0b892f8a` 是 `div(ts_sum(div(abs(returns), free_turn), 20), 20)`，|RankIC| 只有 0.005，却繁衍出 96.6% 的节点。
- 原因：图搜索按父节点做"局部变异"，而 prompt 又禁止参考父节点以外的信息。因此**种子的字段组合会一路遗传下去**，最初带进来的 `free_turn` 永远出不去。

### 2.3 新因子与已有因子高度相关

- 新节点出生时与图中已有节点的最大 |corr|：
  - 中位数：0.76 / 0.60 / **0.83**
  - ≥0.7 的比例：61% / 36% / 67%
- 只看 |RankIC|≥0.02 就接收，**没有冗余门槛**。
- 符号翻转的近似重复也不会被去重：
  - CSI500 有 2 对精确的 `sub(0, X)` ↔ `X` 双胞胎，例如 `sub(0, corr(div(sub(high, low), vwap), free_turn, 20))`。
  - CSI1000 的 top1（`mul(add(rank(decay_linear(A,5)), rank(free_turn)), -0.5)`，RankIC +0.084）与 top2（`add(rank(decay_linear(A,5)), rank(decay_linear(free_turn,5)))`，RankIC −0.081）本质是同一个信号取反。
- 负 IC 节点占比 74% / 57% / 69%：Agent 大量产出"方向相反、内容相同"的因子。

---

## 3. 挖掘的因子总体提升是否不明显？

**结论：是的。**

### 3.1 搜索过程没有上升趋势

- 按出生顺序把节点分成前/中/后三段，平均 |RankIC| 如下：
  - CSI300：0.043 → 0.036 → 0.041
  - CSI500：0.027 → 0.026 → 0.033
  - CSI1000：0.049 → 0.055 → 0.050
- 历史最优出现得很早：

| Universe | 早期 | 最终最优 | 之后 |
|---|---|---|---|
| CSI300 | round 0 已有 0.062 | round 6 达到 0.068 | 19 轮无新高 |
| CSI1000 | round 1 已有 0.081 | round 15 为 0.084 | 只多了 +0.004 |
| CSI500 | round 12 为 0.07374 | round 24 为 0.07374 | 相同骨架换皮 |

### 3.2 子代 vs 父代 ≈ 抛硬币

| 指标 | CSI300 | CSI500 | CSI1000 |
|---|---|---|---|
| \|RankIC\| 提升比例 | 52% | 56% | 52% |
| \|RankIC\| 中位提升 | +0.0006 | +0.004 | +0.003 |
| SelfQuality 提升比例 | 40% | 41% | 52% |
| SelfQuality 平均变化 | −0.002 | −0.030 | +0.040 |

### 3.3 "OOS" 指标没有提供任何样本外信息

- `evaluation/evaluator.py:968-978` 的 `_chronological_segment_means` 只是把**训练期内**的日度 RankIC 序列 `np.array_split` 成 2 段。
- 结果 rank_ic_oos 与样本内几乎相同：
  - CSI300：0.03930 vs 0.03930
  - CSI500：0.02888 vs 0.02888
  - CSI1000：0.05083 vs 0.05083
  - 三个 universe 的符号一致率都是 100%
- 挖掘阶段从未接触验证期（2019-06~2020-12），所以无法发现过拟合或衰减。

### 3.4 最终结果

- 在 LightGBM 回测中，CSI300 的 ARR 是 6.58%，论文为 8.44%；CSI500 是 9.42%，论文为 13.01%。
- IC 类指标与论文接近，但组合收益偏低。这与"因子高度同质、增量信息少"的判断一致。

---

## 4. 修改建议（每条附轨迹实例）

按投入产出排序。S1–S4 是纯 bug 修复，改动小，可以先做。

### S1. 修复数字格式化，禁止科学计数法（expression.py）
- **改法：** `_format_number` 改成不带指数的格式，例如 `format(Decimal(repr(value)), 'f')`。或者让 `_NUMBER_PATTERN` 支持 `(?:[eE][-+]?\d+)?`。两者都做最稳妥。再加一个往返测试：`parse(normalize(e)) == normalize(e)`。
- **实例：** CSI1000 中的 `add(sub(high,low), 0.000001)` 被规范化为 `1e-06`，重新解析失败。所在轮的 4 个尝试全部判 `UNEXPECTED_ATTEMPT_FAILURE`。
- **预期收益：** 收回 36 / 10 / 32 次尝试，占预算的 36% / 10% / 32%。

### S2. 去重屏障按候选隔离异常（controller.py `_BatchDuplicateCoordinator`）
- **改法：** `_compute()` 中逐个候选 try/except。解析失败的候选单独标记为 `INVALID_CANONICAL_FORM`，其它候选照常判重。另外把 `failure_error_code / failure_message` 写入 `candidate_outcomes.csv`，不要落成 null。
- **实例：** CSI300 父节点 `e876ae48` 在 round 15/16/18/19 都是被同轮其它候选连坐，5 次配额 0 产出。即使 S1 修好，以后任何一种新的解析错误仍会以同样方式整轮连坐。

### S3. 把配置真正接到运行时（runtime.py:1785）
- **改法：** 构造 `CosmosAlphaLoop` 时补上两个参数：
  - `expression_max_depth=config.factor_generation.max_expression_depth`
  - `max_validation_repair_attempts=config.factor_generation.max_validation_repair_attempts`
- 另加一条启动断言：config 里的每个字段都必须被某个组件消费，防止同类"写了不生效"的问题。
- **实例：** CSI500 的 `mul(-1, mul(mul(rank(sub(div(close, vwap), 1)), …), add(0.5, mul(0.5, rank(volume)))))` 深度只有 10，在配置的 15 以内，却被判 `COMPLEXITY_EXCEEDED`。这类误拒共 35 / 18 / 21 次。

### S4. 负数检查只作用于窗口参数（expression.py `_validate_future_access`）
- **改法：** 根据算子签名，只检查 window 位置上的参数（`ts_*`、`decay_linear`、`delay`、`delta`、`corr` 等的最后一个整数参数）是否为负。普通标量 `-1`、`-2` 一律放行。
- **实例：** `rank(decay_linear(mul(corr(sub(high,low),free_turn,20),-1),10))` 被判 `FUTURE_DATA_ACCESS`。12 / 15 / 18 次误判中，窗口位置上的负数为 0 个。

### S5. 打开修复，并扩大可修复错误集
- **改法：** 在 S3 的基础上，把 `COMPLEXITY_EXCEEDED` 加入 `_REPAIRABLE_VALIDATION_CODES`，并在修复 prompt 中给出拍平的提示。最好同时提供 `relu / max(x,0)` 这类算子，或在 capability view 里注明。
- **实例：** CSI300 被拒的深度 9 表达式里反复出现 `div(add(X, abs(X)), 2)`。这是 Agent 用 `abs` 手写 ReLU，一个 ReLU 就多占 2 层深度：
  `mul(div(add(sub(rank(...),0.5),abs(sub(rank(...),0.5))),2), div(add(sub(rank(...),0.5),abs(sub(rank(...),0.5))),2))`
  - 有 relu 算子时，它会自然收敛到深度 6 左右。
  - 当前修复调用只有 0 / 1 / 1 次，而无效表达式有 47 / 34 / 40 个。

### S6. 父节点冷却 + 失败记忆
- **改法：**
  - (a) 框架错误（`UNEXPECTED_ATTEMPT_FAILURE`、校验误拒）不计入 `max_expansions_per_node`。
  - (b) 同一父节点连续 k=2 次在"真实评估"后 0 产出，就降低其 Pareto 选择权重或冷却 N 轮。
  - (c) 在 graph design request 里附上该父节点最近 3 个子代的表达式、RankIC 和失败原因（只附本父节点的谱系，不违背"父节点为中心"的设计），避免重复同一变异。
- **实例：**
  - CSI300 `3a5e598d` 在 round 13–17 连续被选 5 次，只产出 1 个子节点，fertile 尝试为 0。
  - CSI300 `e876ae48` 在 round 14–19 被选 5 次，0 产出。
  - 落在 0 产出父节点上的尝试一共 34 / 4 / 47 次。

### S7. 增加种子多样性 + 字段覆盖引导
- **改法：**
  - `initial_node_count` 从 2 提高到 6–8，并要求种子覆盖不同字段族（价格位置、量、隔夜跳空、波动率、动量）。
  - 在设计 prompt 中加入"本图字段覆盖率"统计，对低覆盖字段（如 `open`、`turn`、`returns`）给出探索奖励，或在 Selector 中加入字段族多样性目标。
- **实例：**
  - CSI500 中 141/146 个节点来自 `|RankIC|=0.005` 的种子 `div(ts_sum(div(abs(returns), free_turn), 20), 20)`。
  - `free_turn` 出现在 95% 的节点中，`open` 是 0%。
  - 假设文本中 momentum 只占 2%，industry 只占 2%。

### S8. 出生冗余门槛 + 符号不变去重
- **改法：**
  - 规范化时把 `sub(0,X)`、`mul(X,-1)`、`mul(-1,X)`、`mul(X,-c)` 折叠为 `X`（记录符号），用折叠后的形式判重。
  - 接收时增加冗余门槛：与库中已有因子的 |corr| > 0.9 就拒绝，0.7–0.9 之间要求 |RankIC| 比相似因子高出 δ。
- **实例：**
  - CSI500 精确双胞胎：`sub(0, corr(div(sub(high, low), vwap), free_turn, 20))` 与其原式同时在库中。
  - CSI1000 的 top1（RankIC +0.084）与 top2（−0.081）是同一信号的正负版本。
  - 出生时最大 |corr| 的中位数达 0.83（CSI1000），67% 的新因子 ≥0.7。

### S9. 引入真实的样本外反馈 + 平台期早停
- **改法：**
  - `rank_ic_oos_*` 改成在验证期上计算；若不允许挖掘阶段接触验证期，就至少改名为 `rank_ic_segment_*`，避免误导。
  - 在 SelfQuality 中加入验证期 RankIC 衰减惩罚。
  - 当连续 N 轮（如 8 轮）最优 |RankIC| 和 Pareto 前沿都没有改善时，提前结束或触发"重启 / 换种子"。
- **实例：**
  - 三个 universe 的 IS vs "OOS" 均值都相同（CSI300 0.03930 vs 0.03930），说明该指标没有信息量。
  - CSI300 最优因子出现在 round 6，之后 19 轮（约 76 次尝试、约 180 万 token）没有新高。

### S10. 接收标准改为"增量贡献"
- **改法：** 接收条件从 `|RankIC| ≥ 0.02` 改为：对库中已有因子做截面正交化后，残差 RankIC 仍 ≥ 阈值。或在选父时用 Fertility 中的"子代超过父代"作为强信号。
- **实例：** 子代超过父代的比例是 52% / 56% / 52%，中位提升只有 +0.0006 到 +0.004，说明当前变异基本是随机游走。同时 CSI300 接收了 74 个因子，但出生相关性中位数为 0.76，大部分因子的增量信息很少。

---

## 5. 建议的验证方式

1. 先做 S1–S4（约 30 行代码改动加单测），用同样的种子重跑 CSI300。重点看三项：零子节点尝试数是否从 48 降到个位数、节点数是否增加、LightGBM ARR 是否变化。
2. 再叠加 S6–S8，观察 `free_turn` 占比、最大谱系占比、出生相关性中位数是否下降。
3. 每种配置跑 3 次，才能和论文的 3 次均值 ± 标准差对比。
