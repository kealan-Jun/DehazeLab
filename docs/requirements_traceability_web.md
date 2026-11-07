# Web 需求—设计—实现—验收对应表

最终补充 2026-10-15：七个正式seed42神经模型已实际完成浏览器提交、切换和下载，CLI/API/浏览器PNG逐字节一致；实验页接入完整22×500真实指标，三个种子均值与样本标准差和成本均来自冻结报告。用户真实手机单指拖动、双指缩放和滑块验收通过。最终汇总见 `reports/verification/frontend_final_acceptance.json`。以下记录保留2026-10-12阶段的实际验收范围，其中“待权重／待正式结果／待触摸”的历史状态已由本补充及相应最终证据更新。

验收日期：2026-10-12（Asia/Shanghai）。此表严格区分实际 HTTP / 浏览器 / 进程验收与隔离测试替身。当前 DCP 加引导滤波可用，正式神经权重尚未登记，神经模型业务验收待补。公共 astronaut 合成雾图片只作软件功能夹具，不计算或引用 RESIDE 研究质量结论。

| 需求与异常 | 设计 / 实现位置 | 已实际执行的证据 | 状态 |
|---|---|---|---|
| 单张上传、预览、选择和真实去雾 | `api/app.py submit`、共享 `InferencePipeline`、前端工作区 | 旧界面公共 QA 图 DCP 512×512；重设计工作台 ITS 620×460 图，item `50276672fab344ba9b523a2eb8fa197c`；`redesign_1440x900_result_final.jpg`；`frontend_redesign_runtime.json` | DCP 完成；神经权重验收待补 |
| 批量、真实进度、部分失败 | batch + items 细粒度记录；`public_batch` 汇总实际终止项 | `reports/web_acceptance.json` 混合有效图与损坏图，成功 1 / 失败 1 / partial_failure true | 完成 |
| 原始 AOD-Net、Full 与研究模式 | 真实 registry、严格来源 / 校验；不可用卡片禁选 | 实际 Full 上传 409 MODEL_UNAVAILABLE；页面 1 / 8 可用；测试无随机回退 | 神经版本选择已实现但实际处理待正式权重 |
| 原图 / 输出比较 | 源坐标共享缩放、平移；持久 source_id 与批次隔离同图，解码尺寸检查 | 新界面实测 Home/End 0/100、方向键、鼠标拖动、100%→125% 并排缩放和同源 x+50 平移；多模型来源关联由隔离测试验证 | DCP 前后比较完成；实际多神经同图比较待补 |
| 单张下载与成功子集 ZIP | 仅 succeeded；ZIP 含说明.json | 本地实际 HTTP PNG 与实际 CLI PNG 字节一致；部分失败 ZIP 成功子集；root 浏览器 ZIP `dehaze-5b4cbafd.zip` 下载 CRC 与 PNG + 说明验证 | 完成 |
| 历史、详情、重试、保留期限 | SQLite 持久化、retry_of / attempt、7 天清理 | 实际 HTTP 历史与详情；损坏输入独立重试仍诚实失败；过期实际删除目录 / HTTP 410 | 完成 |
| 取消请求与实际停止 | queued 立即终止；running 边界取消 | 独立 port 8011 实际 DCP：running、cancel_requested true，最终 cancelled，无输出 URL | 完成；非抢占取消明确 |
| 图片大小、尺寸、格式校验 | 实际 decode、verify、EXIF、RGB，12 MiB / 24M 像素 / 16 张限制 | 实际损坏图逐项失败、>12 MiB HTTP 413；像素 / 批量上限和 EXIF 方向由隔离集成测试验证 | 完成；后两项非视觉试验 |
| 队列有限、近同时请求隔离 | SQLite BEGIN IMMEDIATE 容量检查 + 批次插入；唯一任务目录 | 实际 DCP 运行时第二请求 HTTP 429；两个线程同时准入只有一项成功的隔离事务测试 | 完成 |
| 重启无永久 running | 启动 recover：running -> failed，queued 保留 | 仅独立自行启动 child 被 SIGKILL，重启后真实 HTTP 返回 SERVICE_RESTARTED；`web_recovery_acceptance.json` | 完成；queued 恢复另由状态测试验证 |
| 原子发布和取消 / 超时输出控制 | `.pending.png`、replace 后才 succeeded | 实际取消无结果；超时结果不发布由隔离 TestPipeline 测试验证 | 完成；超时是调用后判定，不是抢占截止 |
| 过期清理与失败重试 | 无活动项才删除；删成功后标 expired | QA-only 数据库 expiry 设为过去、真实 worker 重启清理，目录消失且 HTTP 410；删除拒绝保留清理资格的隔离测试 | 完成；未等待七天自然到期 |
| 模型 / 实验说明读取真实产物 | `GET /api/models` / reports；实际 experiment_summary 文件 | 模型 availability 来自真实注册；无正式结果显示待生成，无静态指标 | 实现完成；正式研究结果待实际生成 |
| 本地部署、服务 / 模型健康分离 | 单 API 进程锁、CPU 默认、配置、同源静态文件 | 本地 8000 API + 前端 + worker 实际运行；health neural_model_ready false / DCP ready | 完成 |
| 界面响应与键盘基础 | 语义按钮、标签、focus、range、CSS 断点 | 四指定视口及 320×740 截图由 root 保存；17 前端风险测试、TypeScript 严格构建与 ESLint 通过；最终浏览器报告另记录实际触摸/焦点与网络状态 | 布局截图已生成；具体交互以最终浏览器验收为准 |

自动测试文件 `tests/integration/test_web.py` 含 10 个针对风险的用例。TestRegistry / TestPipeline 明确仅在测试内使用，不能作为神经模型运行或正式实验的证据。真实 HTTP 验收脚本 `tests/e2e/accept_web.py` 和真实进程恢复验收 `tests/e2e/accept_recovery.py` 均调用实际 DCP，共享算法没有测试替换。

## 澄景重设计的精确对应

| 追加要求 | 实现及风险约束 | 证据与限制 |
|---|---|---|
| 正式品牌、四导航、紧凑状态入口 | AppShell / domain / index.html；SVG 图像标识；帮助区域承载 API 与设备 | 前端源未残留身份 / 阶段文案；真实截图显示澄景 / DehazeLab |
| 216 px 导航、60 px 工具栏、320 px 面板、固定主按钮 | tokens.css / style.css；面板内部滚动；112 px 批量缩略条 | 1366×768、1440×900、1920×1080 截图；尺寸布局由 root 实测 |
| 可用方法优先，未就绪折叠 | MethodSelector；actual registry 可选，禁用原因可读 | SSR 风险检查及真实未就绪截图；7 个神经版本不伪装可用 |
| 四观察模式、适应窗口、100%、同步变换 | ImageViewer / viewerMath；sourceKey / 元数据与实际解码尺寸检查 | 5 个坐标风险用例；桌面真实比较和同步缩放平移已实测；实际触摸状态另记 |
| 同名、跨任务与不同尺寸不串图 | jobSources / comparisonResults；generation、AbortController 与图片加载守卫 | 3 个来源隔离用例；新任务仅显示原图；实际历史对应由 root 浏览器检查 |
| 生命周期及重复操作 | useUploads URL 释放、图像监听清理；序列请求和同步提交标志 | 取消请求的 AbortError 不显示错误离线；实际重复点击由 root 验收 |
| 部分失败仍可下载成功子集 | ProcessingPanel 将 ZIP 入口与当前项 output 分离，按整批成功数显示 | root 4 项批次 3 成功 / 1 损坏发现旧入口问题后修正；精确 SSR 回归通过；浏览器复查由 root 记录 |
| 对比度、焦点、移动面板 | 普通文本 tokens；导航抽屉 / 底部面板焦点约束及恢复；44 px 触屏主控件 | 选中导航文字由 #147D73 调至 #126F66，背景 #EDF4F2，对比 5.391:1；关键普通文字组合测试≥4.5 |
| 不修改源或结果像素 | 显示无滤镜 / 混合 / opacity；共享实际 CPU DCP | 新 ITS 输入与 API decoded RGB 相等，API/CLI PNG 字节及 RGB 相等；输出 SHA 见 frontend_redesign_runtime.json |
| 来源身份持久及旧库兼容 | SQLite schema 2 添加列前一致性备份，重试/过期保留 source_id | 2 个精确后端回归；生产实际迁移前后所选记录身份、路径、状态和尺寸相同 |
| 实验页真实报告与边界 | 评价 / 训练状态表与报告详情同源，尚无正式结果时明确空态 | 当前无正式神经评价，曲线/统计质量的真实验收待研究产物，不用示例数据补齐 |

最终构建与风险检查记录为 `reports/frontend_redesign_checks.log`，新 ITS 结果对照为 `reports/frontend_redesign_runtime.json`。8012 隔离真实 DCP 状态服务的进程、命令、完成 / 取消 / 过期任务及测试时钟注入范围见 `reports/frontend_redesign_states.json`；它与 8000 主数据库分离。
