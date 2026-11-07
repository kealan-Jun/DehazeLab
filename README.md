# 澄景 DehazeLab

澄景图像去雾与模型评测系统。项目同时维护原始 AOD-Net、编码器—解码器新骨干、多尺度与注意力消融、公开数据审计和可恢复实验队列。

正式研究实验与系统验收已经完成：7架构×3种子各80轮，22个最终评价身份各覆盖完整500图，保留11,000条逐图指标和8项成本测量。七个神经模型已严格登记并通过浏览器实际推理、切换和下载验收，用户真实手机触摸验收通过。最终文件与核验记录见 [交接说明](docs/final_handoff.md) 和 [状态记录](docs/project_status.md)。

## 本机启动

环境实际安装在本地数据SSD：`/srv/sentinel-data/LocalWorkspaces/DehazeLab/.venv`，工作区 `.venv` 是兼容链接。Python 3.10.12、PyTorch 2.8.0+cu128，实际GPU为RTX 3090 Ti。完整版本与空间审计见 [环境报告](reports/environment.md)。

新环境安装需先满足存储契约，再执行：

```bash
UV_PROJECT_ENVIRONMENT=/srv/sentinel-data/LocalWorkspaces/DehazeLab/.venv UV_CACHE_DIR=/srv/sentinel-data/LocalWorkspaces/DehazeLab/uv-cache uv sync --locked --group dev
cd frontend
npm ci
npm run build
cd ..
.venv/bin/python scripts/serve.py --config configs/serving.yaml
```

生产式本地启动由FastAPI同源提供已构建前端，访问 `http://127.0.0.1:8000`。开发前端使用 `npm run dev`，后端保持相同接口。API仅绑定本机，默认CPU单工作进程；训练占用项目GPU时，服务仍可运行。使用前台终端的Ctrl+C停止服务；再次运行相同命令会保留任务记录，并按实际重启规则恢复等待任务、标记中断的运行任务。详见 [部署](docs/deployment.md) 和 [接口](docs/api.md)。

## 数据与训练

完整公开数据、收据和归档放在经核验NAS，当前工作子集放在有上限的SSD缓存。读取NAS前必须核验CIFS来源及host sentinel；不能在未挂载目录创建替代文件。缓存上限40GiB，系统盘和本地数据盘分别预留50与80GiB。详见 [数据说明](docs/data.md)。

完整审计和21次独立训练均已完成。现有结果无需重启训练或最终测试。只读核验：

```bash
.venv/bin/python scripts/finalize_experiments.py --status
```

正式训练入口要求已审计清单、真实ITS训练/验证、共同预算批准和相同清单哈希。配置仍为候选状态时，队列会拒绝运行。训练的 `last.pt` 支持完整epoch边界恢复：

```bash
.venv/bin/python scripts/train.py --config configs/full.yaml --resume /absolute/local/run/last.pt
```

不要修改已开始运行的模型或配置后继续同一run；恢复校验会拒绝配置、结构或清单变化。正式队列在本地SSD的 `formal_experiments.sqlite3`，源码以校验后的zipapp冻结。确认原进程已经退出并核实项目租约后，才恢复原队列：

```bash
.venv/bin/python scripts/launch_formal_queue.py --snapshot /srv/sentinel-data/LocalWorkspaces/DehazeLab/source_snapshots/dehazelab-training-budget-20261012-v1 --resume
```

预算为80轮、batch4、256图块、7架构、3种子，共21次。项目GPU锁和队列锁防止内部重复占用；执行时不停止其他项目进程。配置、实际运行身份和恢复语义见 [训练协议](docs/experiments/experiment_plan.md)。

## 评价与文档

首次SOTS最终评价前冻结清单、版本、权重、种子和指标，完整覆盖500个有雾样本；失败样本必须显式报告。最终评价已完成且协议保持冻结。以下是原执行与重建入口，复核现有结果优先使用上面的 --status，避免重新训练或重复最终推理：

```bash
.venv/bin/python scripts/finalize_experiments.py --execute --resume
.venv/bin/python scripts/build_reports.py
.venv/bin/python scripts/build_design_figures.py
.venv/bin/python scripts/build_documents.py
```

论文编写使用单独的Codex文档运行时，`scripts/build_documents.py`只是调用入口，未向训练环境混入排版依赖。原始Word文件、自动目录刷新副本、渲染记录及保守正文计数相互区分。最终稿导出受真实实验与系统验收门槛约束。

## 质量检查

```bash
.venv/bin/ruff check src scripts tests tools
.venv/bin/ruff format --check src scripts tests tools
.venv/bin/mypy src/dehaze scripts
.venv/bin/pytest
cd frontend
npm run build
npm run lint
```

各阶段实际执行记录保存在 `reports`，不能将命令本身当作已通过证明。澄景重设计已完成DCP、布局、七模型真实神经推理、正式结果分析和用户手机验收，见 [最终浏览器证据](reports/verification/frontend_final_acceptance.json)。

模块扩展与故障定位见 [开发说明](docs/development.md)，用户操作见 [使用说明](docs/user_manual.md)，基础到复现见 [学习手册](docs/learning_guide.md)，追问练习见 [答辩问答](docs/defense_qa.md)。最终论文与答辩使用同一冻结结果，正文保留S无稳定收益与Full失败案例。历史阶段材料继续按原状态标识，最终文件以 final_delivery_manifest 为准。
