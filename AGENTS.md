# DehazeLab execution contract

Implement the user's full prompt at `/home/x1/下载/Codex_图像去雾课题_完整执行提示词.txt` faithfully. Never invent data, trained weights, results or completion. Preserve source materials.

Code lives in this workspace. The isolated environment, active runs, current weights, job SQLite and bounded working cache live at `/srv/sentinel-data/LocalWorkspaces/DehazeLab`. NAS bulk root is `/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab`. Before every bulk NAS operation verify CIFS source `//RealityLoop.local/backup_data` and host sentinel `.storage-volume.json`. No fallback under an unmounted NAS.

Cache limit: 40 GiB, LRU eligible source cache; never evict live job data. Minimum free space: system 50 GiB, local data 80 GiB. Completed experiment outputs and recoverable archives go to NAS after verified copy. No changes to other projects or their GPU processes. Single project GPU owner; coordinate training and serving with a local advisory lock.

Agents own separate areas: data preparation (`data`, download/prepare scripts), models/training/evaluation (`models`, `metrics`, `training`, `inference`, train/evaluate scripts), Web (`jobs`, `api`, frontend, serve scripts). Root owns integration, configs, docs and final evidence. Communicate API contracts before integration.

All formal experiments use verified real ITS; SOTS is final test only. Synthetic test fixtures are labelled and never reported as research evidence. Missing trained models remain unavailable. Persist honest status in docs/project_status.md.

User preference confirmed 2026-10-12: leave school, college/major, name, student ID and advisor fields as “待填写” for now. Continue experiments and material preparation; do not request these identity fields again unless the user changes this preference.

User update confirmed2026-10-15: populate identity from docs/student_identity.json, based on the newly supplied original opening report and user-confirmed school 吉林外国语大学. This supersedes the earlier 暂不填写 preference for these fields. Preserve the original report bytes; do not invent signatures, approval dates or unprovided credentials.

## GitHub repository scope — user confirmed 2026-11-07

This project is synchronized only to the private personal repository `https://github.com/kealan-Jun/DehazeLab.git`. Do not create, recreate or push a company repository for this project. Preserve this boundary when configuring another computer.
