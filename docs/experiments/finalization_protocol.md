# 正式实验最终执行入口

训练队列继续使用冻结的本地 SSD zipapp，与后续评价脚本编辑分离。当前最终评价尚未执行。入口在仓库目录、原 `.venv` 环境中运行：

```bash
.venv/bin/python scripts/finalize_experiments.py --status
.venv/bin/python scripts/finalize_experiments.py --execute
# 同一命令天然校验并恢复；也可显式写明：
.venv/bin/python scripts/finalize_experiments.py --execute --resume
```

`--status` 只读训练运行状态、清单与来源记录，保存 `reports/verification/finalization_readiness.json`，不读取 SOTS 图像做模型推理。须有精确配置 SHA 对应的全部 21 项 SQLite 成功记录，每个运行完成 80 轮、属于 `formal_real`，注册的 best 路径与 SHA 匹配，完整 last checkpoint、验证轮清单、PSNR 选权及训练 zipapp 来源一致。未完成或任何校验不符时，`--execute` 返回非零；不会创建最终冻结或产生模型测试成绩。

通过后生成独立 `docs/experiments/freeze.json`，记录 7 架构×3种子的具体 `model_id@run_id`、best 与 last 权重 SHA、训练预算、清单 SHA、指标版本/处理协议、预处理、输出裁剪、DCP 参数、统计比较清单与评价源码哈希。推理统一 float32、关闭 AMP/TF32，记录实际线程与设备协议；benchmark 为 NCHW 连续 `[1,3,512,512]`、20 次预热、100 次同步计时。传统 DCP 使用 CPU，并明确布局与耗时范围。冻结已经存在时严格比对语义，不因新权重、参数或源码改变而覆盖旧记录。

SOTS 一次比较 21 个神经训练运行及 DCP，共 22 个评价身份（7 个神经架构的 21 个独立训练身份，加 1 个传统方法），每个必须完整覆盖同一 500 个 sample_id。每个模型的 CSV、汇总及校验回执先写到临时目录，完成后原子提交。恢复时验证已提交 bundle 的协议、CSV/汇总 SHA、样本覆盖、run 与权重身份，再跳过该模型；不会重新推理或覆盖其指标文件。模型中途退出后的未提交数据不算完成，该模型会重做。整体部分完成显示 `partial`、`coverage_complete=false`，不得生成完整统计结论。全部已提交且总汇总已成功时，重复执行不改原汇总时间或指标文件。

成功终态再次执行时，先重新核验全部训练身份、冻结协议、22×500实际CSV与回执、统计结果、完整训练历史及成本记录，通过后直接返回原成功状态。`finalization_status.json`的原始字节、started_at和finished_at保持不变，因此已发布图表的来源指纹仍可验证复用。来源或产物改变时拒绝执行，不重新推理、测量或覆盖成功记录；该拒绝不将被修改的产物视为有效。只读readiness报告可刷新，与冻结结果和成功状态分开保存。

全部 22 模型覆盖通过后生成 seed 统计与原图配对分析。每个种子先取完整 500 幅平均逐图 PSNR/SSIM，再对 3 个独立训练种子取均值、样本标准差（ddof=1）。DCP 只实际评价一次，作为固定比较项，不复制成三次独立运行。Δ 在相同 seed、sample_id 上相减；输出逐图 Δ 与每个清晰原图组 10 个雾化版本平均的 Δ。清晰原图组为解码 RGB 内容身份，共 50 组，不称为已证实的房间或场景；不将 1500 个种子图像行或 50×3 个种子原图组当成独立样本，不自动声称显著性。

输出目录 `reports/evaluation/<training-freeze-id>-final-v1/` 下包含每模型 `model_results/<ref-hash>/per_image.csv`、完成回执、总汇总及 `statistics/`。统计包括 `seed_statistics.json`、`per_original_group.csv`、`paired_per_image_deltas.csv` 与 `paired_original_group_deltas.csv`。独立成本文件 `benchmark-<final-freeze-id>.json` 含 7 个主种子模型及 DCP 的真实参数量、卷积 MAC/FLOP、latency 分布、吞吐、布局、设备与 CUDA 分配峰值；它使用已标明的常量计时张量，不用于质量评价。完整成本文件及统计也以 SHA 回执校验，恢复时保持原结果。评价和成本运算在模型搬入 CUDA、分配输入及前向之前持有共同 GPU 租约；传统方法的 CPU 路径不冒称 GPU 推理。输出配置落在 NAS 或经链接转向 NAS 时，每个模型提交和统计读写先验证实际 CIFS 来源与主机 sentinel，其他挂载位置被拒绝。活动状态与当前测试权重继续位于本地 SSD，长期历史按可恢复归档契约迁移。

当前实际门禁验证凭据为 `reports/verification/finalization_current_guard.json`：训练尚未全部完成，执行被拒绝，最终冻结不存在，评价目录未新增输出。工程测试中的人工 CSV/图像只位于 pytest 临时目录，明确标为 unit fixture，不是正式实验成绩。最终图表、论文结果与完成状态必须等待真实执行产物；完成后按项目存储契约归档可恢复历史。
