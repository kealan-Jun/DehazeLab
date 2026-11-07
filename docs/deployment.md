# 本地部署、停止与维护

在项目根目录操作，Python 隔离环境位于本地数据盘 `.venv`，依赖锁为 `uv.lock`；前端锁为 `frontend/package-lock.json`。

```bash
uv sync --frozen
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python scripts/serve.py
```

浏览器打开 `http://127.0.0.1:8000`，API 文档 `/docs`。配置 `configs/serving.yaml` 控制根目录、设备、端口、上传 / 队列限制、七天保留及超时。也可 `scripts/serve.py --port 8010` 启动独立测试实例，但若共享同一 storage，服务锁会拒绝第二实例。独立测试必须使用另一个本地 SSD storage_root。服务只支持一个 API 进程，不能 `--workers 2`，不能同时热重载产生两个 worker。

开发前端：`npm --prefix frontend run dev`；Vite `/api` 代理至 `127.0.0.1:8000`。修改构建产物后刷新浏览器，修改后端后 Ctrl+C 停止本项目进程并按原命令启动。不要终止其他项目进程。终止时当前推理可延迟退出，重启会将遗留 running 记 SERVICE_RESTARTED、保留 queued 并继续处理。失败项通过页面重试，不直接修改 SQLite。

任务数据库在 SSD `storage_root/jobs.sqlite3`，WAL 与锁保持同盘。任务目录 `files/<batch UUID>` 隔离输入与结果；下载 ZIP 是临时文件，请求结束删除。worker 每 60 秒清理已过期且无活动项的文件，删除失败记录日志并重试。元数据保留；历史只返回最近 100 批。当前没有自动裁剪元数据数据库，长期高频部署需后续新增归档策略，不能宣称无限存储能力。

重设计兼容升级使用 SQLite schema 2。首次打开缺少 source_id 的旧数据库，初始化先以 SQLite backup API 将一致性副本保存到 `storage_root/migration_backups/jobs-before-source-id-<时间戳>.sqlite3`，再事务增加列并回填既有输入身份；原任务编号、状态和文件保留。未知 schema 版本拒绝启动，不自动重建数据库。现有已过期且路径已清空的旧项只能用逐项编号回填身份，不臆造已丢失的同图关系。不要删除生产库来解决版本问题。

默认 CPU 可在 GPU 正式训练期间运行。切换 CUDA 必须确认项目训练队列释放 GPU；共享管线使用项目 advisory GPU lock、最多一个模型缓存。当前 300 秒超时采用调用返回边界判定，不能强行中断正在执行的内核；取消同理。阻塞计算会延迟队列后续项，需要真实负载测量后调整图片限制。服务不是公开网络生产部署，未提供鉴权、TLS 或公网验收。

查看 `GET /api/health` 区分服务健康、worker 存活、任一方法可用、神经权重可用。DCP 就绪不能代表七个架构的正式实验训练完成。模型来源由 reports/model_registry.json 指定；正式登记须包括 architecture、run_id、checkpoint SHA256、formal_real / succeeded 以及处理协议。缺失或不匹配权重拒绝加载。

运行验证：

```bash
.venv/bin/pytest tests/integration/test_web.py -q
.venv/bin/python tests/e2e/accept_web.py
npm --prefix frontend run test
npm --prefix frontend run build
npm --prefix frontend run lint
```

真实本地 HTTP 功能验收输出 `reports/web_acceptance.json`、`reports/web_acceptance_run.log`。验收脚本使用明确的公共合成雾功能夹具，不参与研究指标。正式神经权重现已登记，七模型切换、同图比较、下载及CLI/API/浏览器PNG字节一致性已实测通过，见 reports/verification/neural_web_runtime.json。用户手机触摸证据另见 phone_touch_user_acceptance.json。
