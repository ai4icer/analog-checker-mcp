# analog-checker-mcp

[English](README.md) | 简体中文

🌐 **项目主页 / Project homepage：https://ai4icer.github.io/analog-checker-mcp/**（[中文主页](https://ai4icer.github.io/analog-checker-mcp/zh/)）

**面向 IC 设计评审的确定性检查器 — 覆盖 PLL、ADC、LDO、运放、EM、CDAC 与热设计。CLI + MCP + Agent Skill。**

把相位噪声曲线和 PLL 指标变成 AI agent（或 CI）可信的 pass/fail 结论。

> 为什么不直接问大模型？因为抖动积分带宽、SSB 换算系数和 FoM 口径恰恰是自由文本推导最容易出错的地方。这些检查器带单位感知、结果可复现，并附带公式与假设说明。

## 快速开始（10 秒）

```bash
pip install -e .
aask pn2jitter --csv examples/pn_sample.csv --f-lo 1e4 --f-hi 1e7 --carrier 3.6e9
aask spur-mask --csv examples/spurs_sample.csv --mask-dbc -50
aask fom --jitter-fs 111 --power-mw 5
```

示例输出（`examples/pn_sample.csv` 实际运行结果，节选）：

```json
{"rms_jitter_fs": 64.02, "integrated_dbc": -59.79,
 "band_hz": [10000.0, 10000000.0], "carrier_hz": 3600000000.0,
 "assumptions": ["SSB L(f), factor 2 to phase variance", "log-log interpolation",
                 "behavior-level, not silicon-measured"]}
```

输入 CSV 须为严格的两列数值；`#` 注释行与文本表头会自动跳过。半数值首行会被判为脏数据而非表头，多余列会被拒绝而不会静默忽略。非法输入以退出码 `2` 退出，并输出单行错误（不打印 traceback）。所有结果为行为级模型结果，非硅实测。

## 检查器列表

| 检查器 | 回答的问题 |
|---|---|
| `pn_to_jitter` | 相噪 CSV → RMS 抖动（fs/UI），始终标明积分带 |
| `spur_mask_check` | 杂散表 vs 模板 → 余量 + 最差杂散 + 结论 |
| `adpll_fom` | 抖动–功耗 FoM，显式标明口径约定 |
| `adc_fom` | SNDR → ENOB，Walden（fs 口径）+ Schreier FoM |
| `ldo_check` | 压差、效率、功耗与 PSRR 余量 |
| `opamp_check` | 基于 gm、Cc、Itail 的 Miller GBW / 压摆率 / 输入噪声 |
| `em_check` | 金属电流密度 vs PDK jmax 与通孔数量 |
| `cdac_mismatch` | Pelgrom 单位失配与 MSB 跳变 DNL σ |
| `thermal_check` | Tj = Ta + P·θ_JA 与结温上限判定 |

## 实操示例（行为级，非硅实测）

三个含输入、精确命令、预期输出与测量口径的可运行示例：[docs/examples/](docs/examples/README.md) — [抖动积分](docs/examples/01-jitter-integration.md) · [杂散模板](docs/examples/02-spur-mask.md) · [FoM](docs/examples/03-fom.md)。

准备把任务交给 AI agent？可先查看一页纸的 [Agent Context Checklist](docs/agent-context-checklist.md)（边界、证据与三层验收）。

使用 AI agent 服务执行 Virtuoso/SKILL/Calibre 工作？在采信 API、版本或签核结论前，建议按「手册检索 → 函数探针 → 沙盒/本地执行」三级证据阶梯核查：[Virtuoso Agent Verification](docs/virtuoso-agent-verification/README.md)，内置确定性宣称核查门禁（`python -m analog_agent_skills.verify_claims examples/claims_sample.json`）与配套技能 `skills/virtuoso-verify/SKILL.md`。

希望搭建供 agent 检索与提炼技能的私有论文库？参见 [Literature Library Playbook](docs/literature-library/README.md)（摘要映射、多层分类法、可信度阶梯与 12 个提炼技能示例：分数阶电路、DTC 校准、Miller 补偿、共存评估等；仅提供方法与模板，论文保持私有）。

锚定配套 ADPLL 模型（fc=800 kHz、PM~73°、~111 fs、杂散 −48.9 dBc）：[ai4icer/adpll-modeling](https://github.com/ai4icer/adpll-modeling) · DOI [10.5281/zenodo.25221871](https://doi.org/10.5281/zenodo.25221871)。

![demo](docs/demo.png)

## MCP 服务（零依赖）

`aask-mcp` 通过 stdio 提供标准 MCP 协议（JSON-RPC 2.0），无需额外依赖，可接入任意 MCP 客户端：

```json
{"mcpServers": {"analog-checker-mcp": {"command": "aask-mcp"}}}
```

提供工具：`pn_to_jitter`、`spur_mask_check`、`adpll_fom`、`adc_fom`、`ldo_check`、`opamp_check`、`em_check`、`cdac_mismatch`、`thermal_check`——与 CLI 共享同一套输入与假设，返回结构化 JSON。畸形请求（非对象请求/参数）会返回标准 JSON-RPC 错误响应，不会导致服务循环崩溃。

## 测试

```bash
python -m unittest discover -s tests -v   # 离线运行，仅使用标准库
```

## 相关项目

- [`ai4icer/ic-agent-skills`](https://github.com/ai4icer/ic-agent-skills) — 面向数字/模拟/射频 IC 设计、版图签核、Virtuoso 工作流与科研方法的 playbook 型 `SKILL.md` 集合（原名 `ic-design-agent-skills`）。本仓是其确定性数值检查与证据门禁搭档，与之互补不重叠。
- [`ai4icer/adpll-modeling`](https://github.com/ai4icer/adpll-modeling) — 本仓 FoM/抖动口径背后的行为级 ADPLL 模型（TDC + 数字环路滤波器 + DCO）。

## 当前状态

CLI + MCP 服务 + 9 个数值检查器（`pn_to_jitter`、`spur_mask_check`、`adpll_fom`、`adc_fom`、`ldo_check`、`opamp_check`、`em_check`、`cdac_mismatch`、`thermal_check`）+ 宣称核查门禁（`verify_claims`）+ 2 个 Agent Skill（`skills/pll-check`、`skills/virtuoso-verify`），**37 个离线测试通过**。MIT 许可。

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=ai4icer/analog-checker-mcp&type=Date)](https://star-history.com/#ai4icer/analog-checker-mcp&Date)
