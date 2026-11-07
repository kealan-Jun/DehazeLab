# 可恢复 NAS 导出合同

源代码、环境、活动 SQLite、正在运行的训练与当前权重继续留在本地。导出不会删除、迁移或重命名这些源，不会把环境或数据库放到 SMB 运行。原始完整数据、完成图表和交付档案在核验过的 NAS 项目根保存。

## 初始稳定训练核心快照

```bash
.venv/bin/python scripts/export_artifacts.py --scope core \
  --artifact /mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab/outputs/data \
  --artifact /srv/sentinel-data/LocalWorkspaces/DehazeLab/source_snapshots/dehazelab-training-budget-20261012-v1
```

core 包含 src、scripts、configs、data 清单和来源规格、tests、README、AGENTS、依赖锁、稳定的数据章节/数据报告/模型来源，明确标为训练核心快照。前端、其他正在修订的论文章节、交付文件、截图、活动数据库、live runs、原始 bulk 图片和当前权重默认不含。完整数据已有独立 NAS 原始包与收据，快照不再重复打包整个数据集。

每次创建唯一 `archives/dehazelab-<scope>-<UTC>-<ID>.tar.gz`，不覆盖历史归档。内部 export_manifest.json 记录实际成员、源路径、SHA-256、权限、时间、链接目标、文件系统身份与排除项。符号链接作为链接保存，选中范围内的硬链接关系以 PAX tar 保留，不追踪链接复制活动数据或其他项目。

## 验证和失败闭合

先建立封闭源清单与逐文件指纹，复制到有界 SSD 临时快照，再核验成员集合、内容及元数据未变化。新建、删除和同大小改写都导致失败。生成 tar 后逐成员重读检查大小、SHA-256、类型、链接目标与权限；本地通过后传入 NAS `.partial`。NAS 副本重新计算完整 tar SHA-256并逐成员验证，再次核验源清单，全部通过后才原子发布完整归档，最后写独立 `.receipt.json` 成功收据。

每次 NAS I/O 前核验实际 CIFS 源 `//RealityLoop.local/backup_data` 与 host 根 `.storage-volume.json`。未挂载、错误或离线直接拒绝，绝无本地 fallback。失败部分文件不被称作成功备份，原始源保留；修复后以新 ID 重试。

临时快照和本地 tar 计入 40 GiB 缓存；系统与数据盘保留 50/80 GiB。默认所选源最多 8 GiB，可用 --max-gib 明确设置。结束时只清理工具自己的临时副本，不清理用户源或活动训练数据。

## 后续完整产物和训练归档

文档与前端最终复核后，使用 --scope full --include-frontend；full还包含维护的tools构建/渲染源码与不含秘密的.env.example，恢复后可以重建文档。--include-screenshots 纳入已审定报告截图。用重复 --artifact 指定实际存在且已复核的项目产物目录，例如 NAS outputs/data 与实际交付目录。raw 和 archives 本身禁止递归打包，不存在的产物直接拒绝。QA 临时工作区默认排除，审定 QA 报告和所需完成证据可显式选择。阶段产物按同样规则归档，但收据不将其改称最终研究材料。

--artifact 不能绕过专用接口：本地 runs、storage、weights、cache 和 .venv 路径拒绝，目录内出现原始 SQLite/WAL/SHM、环境文件或包树同样拒绝。完成训练走 --completed-run，活动 SQLite 走 --sqlite-backup；手动选择目录不会变成绕过活动文件保护的入口。

--completed-run 指定 `/srv/sentinel-data/LocalWorkspaces/DehazeLab/runs/<run_id>`。必须成功终态且 best/last 均存在，运行、失败和中断状态拒绝。默认要求 training_kind=formal_real。试跑需显式 --allow-smoke，仍在 smoke_runs 下保存，绝不改成正式结果。配置、历史和权重均经完整内容及源稳定性校验；当前本地环境与权重保留。

## SQLite 一致性快照

```bash
.venv/bin/python scripts/export_artifacts.py --scope full \
  --sqlite-backup /srv/sentinel-data/LocalWorkspaces/DehazeLab/storage/jobs.sqlite3 \
  --sqlite-backup /srv/sentinel-data/LocalWorkspaces/DehazeLab/formal_experiments.sqlite3
```

只对实际存在的本地项目库操作。程序用只读连接和 sqlite3.Connection.backup 将一致的已提交状态写入本地临时库，运行 PRAGMA quick_check、关闭连接、计算 SHA-256，再归档完成快照。不会粗暴复制活动 main/WAL/SHM，不声称包含未提交事务。单库最多 2 GiB，按页面总量及剩余量监控缓存。

数据库元数据不自动包含所有上传和结果图片；媒体须按明确完成范围另行核查归档。只恢复 SQLite 不代表媒体已恢复。活动库不从 NAS 运行，归档库只用于离线恢复。

## 恢复

读取 NAS 前同样核验挂载和卷标。计算 tar SHA-256并与独立收据核对，查看内部清单范围，恢复到新的空本地目录，避免覆盖当前项目：

```bash
.venv/bin/python -c "from pathlib import Path; from dehaze.common.storage import verify_nas; verify_nas(Path('/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab/archives'))"
sha256sum /mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab/archives/<archive>.tar.gz
tar -tzf /mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab/archives/<archive>.tar.gz
mkdir -p /srv/sentinel-data/LocalWorkspaces/DehazeLab-restore
tar -xzf /mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab/archives/<archive>.tar.gz \
  -C /srv/sentinel-data/LocalWorkspaces/DehazeLab-restore
```

检查链接的原前缀兼容性，按 README 和 uv.lock 重建本地环境。数据从保留原包恢复到有界 SSD 缓存，按 source_spec 重建并核对清单；路径或版本变化须有新的派生记录，不能冒充原运行身份。恢复 SQLite 前停止对应本地服务，在本地替换离线恢复副本，导出工具不自动替换正在运行的库。

成功快照证明恢复能力，不代表正式实验、论文或整个课题完成。实际最新路径、SHA、范围与验证时间保存在 reports/artifact_export_latest.json。

2026-10-12 首次真实导出已核验：`dehazelab-core-20261012T092733Z-1e6f8fd3.tar.gz`，5,588,333 字节，219 个成员，SHA-256 为 `fe1340c0f3237be8c65b18a1fb1cc6d51ca83e99f204ac4cb2c39aef4b9d20f6`。范围包含被冻结的 21 项训练队列源码/config 快照和真实数据图；完成训练数与 SQLite 快照数均为 0，前端和截图未纳入。

## 2026年10月15日最终归档入口

当前系统findmnt可能同时返回精确systemd-1/autofs触发层与其上授权CIFS层。冻结源码中的严格单记录校验不改动；最终导出工具通过tools/archive_final_results.py的verify_export_nas，在本进程检查完整记录、精确CIFS来源/挂载点及host sentinel，拒绝其他层和路径。该适配器已有错误share/层/target/host/越界回归。

`tools/archive_delivery.py`先验证最终交付SHA，再走原full导出契约，包含前端、审定截图、142页最终图像、8份最终原生材料、全部21完成运行、冻结训练源码和两个一致性SQLite快照。它随后在有界SSD新临时目录安全解包（data filter），逐源成员重验大小、SHA、类型和链接，并对两个SQLite执行quick_check与正式21成功覆盖核验，清理仅限其私有临时目录。

原始完整数据已有单独NAS项目数据包，不在交付包重复复制；本地活跃环境、缓存、数据库和当前推理权重继续留SSD。七个已验收浏览器输出PNG与截图保留，主任务SQLite备份不代表所有七天到期媒体已经归档。手机隔离QA数据库继续留本地，不混入生产数据。

最终全量归档路径及SHA见reports/final_full_export_receipt.json，真实恢复结果见reports/final_full_restore_verification.json；最终状态和回执在归档后形成独立closeout证据，避免把归档自身校验值嵌入自身。
