# 澄景前端重设计验收

最终补充 2026-10-15：七个正式seed42神经模型已实际完成浏览器提交、切换和下载，CLI/API/浏览器PNG逐字节一致；实验页接入完整22×500真实指标，三个种子均值与样本标准差和成本均来自冻结报告。用户真实手机单指拖动、双指缩放和滑块验收通过。最终汇总见 `reports/verification/frontend_final_acceptance.json`。以下记录保留2026-10-12阶段的实际验收范围，其中“待权重／待正式结果／待触摸”的历史状态已由本补充及相应最终证据更新。

本次修改将原有连续标题、状态汇总和大型方法卡片改为“左导航—中央画布—右操作面板”。品牌统一为澄景 / DehazeLab，系统名为澄景图像去雾与模型评测系统；浏览器标题和四个功能入口均已更新。代码沿用 React、TypeScript、Vite、FastAPI 与实际模型注册和任务契约，未接入测试替身或改变研究推理协议。

## 实现与观察约束

桌面导航 216 px、顶栏 60 px、操作面板 320 px，主操作固定在面板底部。内部内容滚动，未就绪模型折叠，批量缩略条 112 px；较窄桌面侧栏收为图标栏，移动端为导航抽屉与底部操作面板。关闭隐藏导航不进入 Tab 顺序，打开的移动面板约束焦点，关闭后返回原入口。基础颜色、字号和尺度在 tokens.css，图像画布为 #252525，主操作为 #147D73。选中导航普通文字经真实检查由 #147D73 改至 #126F66，配 #EDF4F2 达 5.391:1。

AppShell 负责导航与帮助，ImageWorkspace 组织当前来源与观察状态，ImageViewer 独立实现图像坐标，MethodSelector / ProcessingPanel / ResultFilmstrip 负责方法、操作、反馈与输入切换。统一请求和生命周期 hooks 释放上传预览 URL、解码监听、页面轮询与 AbortController，使用同步提交标志与任务代数阻止快速重复提交及旧响应覆盖。

原图、结果、滑块与并排使用同一来源。适应窗口、100%、缩放和拖动共用源图中心与比例；来源编号、批次和解码尺寸分别防止同名图、跨任务与空间尺寸错误比较。图像没有 CSS 颜色滤镜、混合或透明度处理。100% 是源像素与 CSS 像素对应，浏览缩放不改写结果 PNG。滑块有 44 px 手柄及键盘 Home / End、方向键、Shift 调节，触屏事件支持单指平移和双指缩放；实际触摸验收范围须以最终浏览器记录为准。

任务记录提供真实搜索、状态筛选、查看、下载及重试；模型页从真实登记和报告读取架构、参数量、来源；实验分析当前提供真实评价与运行状态表、报告详情及未生成结果的原因。正式评价尚无产物，不能把报告索引、界面成功或功能测试解释为正式质量曲线已验收。

## 已完成的真实计算和异常验证

重设计后浏览器上传 ITS 训练输入 1000_10_0.74905.png，实际 DCP 生成 620×460 结果，item 为 50276672fab344ba9b523a2eb8fa197c，批次 967a433c88b34091b829758d617d384a。CPU 命令行从校验后的原始训练图片生成结果，与 API 下载 PNG 字节及 decoded RGB 相同，SHA256 为 34f8c96f5573e9564acb60d11faab0cb4af994ba3c1b893e03fedd1fe903ecf6。API 规范化输入像素与已校验源相同。SQLite schema 2 的来源列迁移先备份，既有任务身份、路径、状态和尺寸保存；两项精确回归验证重试 / 过期身份及旧库迁移。记录见 reports/frontend_redesign_runtime.json。

实际桌面检查已验证滑块 Home / End 两端、方向键、鼠标变化，以及并排 100%→125% 后两侧同步平移。四项批次的三成功 / 一损坏揭示当前失败项没有 output 时 ZIP 被错误隐藏；入口已改为按整批 succeeded>0 独立显示，失败项不显示上一项结果或当前 PNG 链接。对应精确回归已运行。断开真实 8012 服务后，帮助窗口曾显示缓存 worker 状态；现在离线时 worker / 神经模型为“未确认”，设备为“上次连接”，不能把缓存当作在线状态。

取消、过期与断网使用 SSD cache/web_qa/redesign_states 下的隔离真实 DCP 服务，不改变 8000 主数据库或正式训练。completed=b2dc3d5fd02c43ddaa0a34c1d3a3795a；实际运行后请求取消得到 cancelled=3993016572b3413a97f6301d777cb60c，无输出；实际成功后仅向隔离批次 68c82af8e6ea47458415ba360e5c5c2b 注入过去 expires，真实周期 worker 删除目录并返回文件 HTTP410。这是加速测试时钟，未等待七天自然到期。PID、启动命令、路径与任务完整状态见 reports/frontend_redesign_states.json；断开与恢复已由 root 真实浏览器复验，隔离服务验收后停止，主8000与训练继续运行，详见[最终真实浏览器记录](frontend_redesign_browser_acceptance.md)。

## 检查与截图入口

17 个前端风险用例、10 个 Web 集成用例、TypeScript 严格构建、Vite 产物、ESLint、Ruff 和 mypy 已通过。保留上游 TestClient 弃用提示。最后执行记录见 reports/frontend_redesign_checks.log；前端未残留用户要求删除的身份与阶段标签。训练运行表的状态使用中文，未识别的真实状态保留原值，完整报告字段不变。

指定视口截图文件已由 root 实际保存：

- reports/screenshots/redesign_1366x768_result.jpg
- reports/screenshots/redesign_1440x900_result_final.jpg
- reports/screenshots/redesign_1920x1080_result.jpg
- reports/screenshots/redesign_390x844_result.jpg
- reports/screenshots/redesign_390x844_panel.jpg
- reports/screenshots/redesign_320x740_result.jpg（更窄移动视口）

空状态、批次反馈、部分失败长文件名、失败及未就绪状态分别见 redesign_1440x900_empty_final.jpg、redesign_1440x900_batch_feedback.jpg、redesign_1440x900_batch_partial_longname.jpg、redesign_1440x900_batch_failure_fixed.jpg、redesign_1440x900_unready_retrylimit.jpg。失败项选中时整批 ZIP 入口已经真实浏览器复验，最终工作台为 redesign_1440x900_result_verified.jpg，最终实验中文状态为 redesign_1440x900_analysis_pending_final.jpg。截图、焦点路径、浏览器下载与真实网络恢复见[最终浏览器验收报告](frontend_redesign_browser_acceptance.md)及 reports/frontend_redesign_browser_acceptance.json。浏览器工具未提供真实双指触摸输入，硬件手势保留未验证，自动或坐标测试不替代它。

当前实际可用方法为 DCP 加引导滤波。神经权重、同图多神经比较、正式实验曲线与统计质量仍需真实训练 / 评价产物；本次前端完成不能替代整个研究课题完成。运行入口仍为 .venv/bin/python scripts/serve.py，浏览器访问 http://127.0.0.1:8000。详细操作与系统边界见 docs/user_manual.md 和 docs/design/web_system.md。
