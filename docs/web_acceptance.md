# Web 实际验收报告

最终补充 2026-10-15：七个正式seed42神经模型已实际完成浏览器提交、切换和下载，CLI/API/浏览器PNG逐字节一致；实验页接入完整22×500真实指标，三个种子均值与样本标准差和成本均来自冻结报告。用户真实手机单指拖动、双指缩放和滑块验收通过。最终汇总见 `reports/verification/frontend_final_acceptance.json`。以下记录保留2026-10-12阶段的实际验收范围，其中“待权重／待正式结果／待触摸”的历史状态已由本补充及相应最终证据更新。

2026-10-12（Asia/Shanghai）完成本地 CPU DCP 业务与异常流程验收。服务器为 FastAPI / 一个持久队列 worker，实际构建 React 前端，地址 `http://127.0.0.1:8000`。神经网络版本因正式权重尚未登记保持不可用，原始模型 / Full 的真实推理和同图多神经模型比较仍待验收；不能据现有软件检查宣称完整研究课题已完成。

## 输入与证据范围

功能图片来自 scikit-image 公开内置 astronaut，通过固定 0.6 图像 + 0.4 白色构成明确的合成雾夹具。输入 SHA256 与路径在 `reports/web_acceptance.json`，512×512；隔离恢复试验将其放大为 3000×3000 JPEG，只为增加实际 CPU 调用时间，不参与任何研究质量评价。未读取 SOTS 作为界面参数选择依据，未显示虚构 PSNR / SSIM。

## 实际业务结果

`tests/e2e/accept_web.py` 对正在运行的真实服务发送 HTTP 请求。单张实际 DCP 输出保持 512×512；使用 `scripts/infer.py --model dcp_guided --device cpu` 实际命令生成同图结果，PNG 字节完全一致。报告保存真实请求到可取得结果耗时、算法阶段耗时与输出 SHA256；这些是功能夹具与当次负载测量，不能推广为吞吐承诺。混合有效 / 损坏图片得到成功 1、失败 1，ZIP 仅包含一个成功 PNG 和说明。重试只创建失败项，损坏图片仍失败；Full 未训练请求 HTTP 409；超过 12 MiB 请求 HTTP 413。错误不会用示例图或其他方法消除。

浏览器已实际通过文件选择器上传、预览并提交，等待进度变为 1 / 1，查看真实输入与 DCP 结果。root 的批次 `5b4cbafde28c497d8acc609bccbdcefd` 已保存桌面并排截图 `reports/screenshots/web_result_desktop.jpg`。浏览器 ZIP 下载 `dehaze-5b4cbafd.zip` 已由 root 检验 CRC 和实际 PNG + 说明内容。子代理另外实际切换滑动 / 并排视图；同图多模型来源关联的 API 测试使用测试内替身，尚不能充当神经模型对比演示。

## 实际可靠性结果

`tests/e2e/accept_recovery.py` 使用独立本地 CPU 实例、port 8011、独立 SSD SQLite；仅停止 / 中断自身启动的子进程。已确认 running 后发送取消请求，返回时仍 running 且 cancel_requested true，最终 cancelled、没有结果 URL。实际 DCP 占用队列期间另一个请求被 429 拒绝。确认 running 后向自身 child 发送 SIGKILL，重新启动后得到 failed / SERVICE_RESTARTED，没有静默重跑。仅对一次性 QA 数据库将 expires 设为过去，真实 worker 启动时删除目录、标 expired，文件请求 410。报告没有把这次加速过期测试写成等待七天自然到期；记录为 `reports/web_recovery_acceptance.json`，日志为 `web_recovery_service.log`。

隔离自动测试补充验证两个请求事务竞争、重试次数限制、像素 / 批量上限、EXIF 定向、私有字段排除和删除失败时保持清理资格。超时测试用明确的 TestPipeline 检查迟到结果不发布，尚未开展真实阻塞内核的超时实验。当前超时与取消都在调用返回边界生效，不能保证 deadline 立即中断运算。服务长期元数据归档未实现；当前历史最多返回一百批，交互文件七天清理，磁盘余量另设最低下限。

## 复核入口

```bash
.venv/bin/pytest tests/integration/test_web.py -q
.venv/bin/python tests/e2e/accept_web.py
.venv/bin/python tests/e2e/accept_recovery.py
npm --prefix frontend run build
npm --prefix frontend run lint
```

`reports/web_checks.log` 保存最后一次检查输出。前端 package-lock、Python uv.lock、服务限制与说明均有实际文件。研究侧正式权重登记后应补齐原始 / Full 切换、同图神经比较和声明负载下的真实耗时 / 内存验收，并同步此表。

## 澄景重设计后的补充验收

工作台已模块化为 AppShell、ImageWorkspace、ImageViewer、MethodSelector、ProcessingPanel 和 ResultFilmstrip，并统一四个页面与正式文案。最终构建包含固定操作区、深灰同步画布、折叠未就绪方法、窄屏导航和底部操作面板。新验证记录 `reports/frontend_redesign_checks.log`：17 个前端风险用例、10 个 Web 集成用例、严格 TypeScript / Vite 构建、ESLint、Ruff 和 mypy 通过；唯一上游 TestClient 弃用提示保留，未隐藏警告。

实际浏览器处理 ITS 训练输入 `1000_10_0.74905.png`，尺寸 620×460，item `50276672fab344ba9b523a2eb8fa197c`，batch `967a433c88b34091b829758d617d384a`。`tests/e2e/accept_redesign_pixels.py` 从校验后的训练 manifest 原图调用 CPU CLI，并从 API 下载该实际结果；PNG 字节与 decoded RGB 均相等，输出 SHA256 为 `34f8c96f5573e9564acb60d11faab0cb4af994ba3c1b893e03fedd1fe903ecf6`。API 输入 decoded RGB 与原始已校验 ITS 源相同，schema 2 迁移前后已有任务的身份、路径、状态和尺寸保留；完整记录见 `frontend_redesign_runtime.json`。此项只验证接口与显示重构没有改变处理协议，未使用清晰参考计算质量结论。

root 实际桌面验证滑块 Home / End 为 0 / 100，方向键和鼠标调整响应；并排从 100% 放至 125% 后平移两图，坐标增量同步。实际混合 4 项批次 3 成功 / 1 损坏发现当前失败项没有 output 时 ZIP 入口隐藏；已将批量下载与当前结果独立，保持失败项无上一项结果，增加精确回归。实际配色检查发现选中导航文字 / 浅底仅 4.470:1；已改文字 #126F66，背景 #EDF4F2，计算 5.391:1，并将该组合纳入自动对比度检查。浏览器截图及最终交互范围由 root 的最终浏览器记录逐项确认，不能用 SSR 结果代替触摸或硬件验收。
