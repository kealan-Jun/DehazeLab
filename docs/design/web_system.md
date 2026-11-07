# 本地 Web 系统设计与验收边界

澄景图像去雾与模型评测系统使用 FastAPI、React / TypeScript / Vite、SQLite 与一个后台线程，面向本地单机图像恢复与评测。API 与前端产物在同一地址服务；服务只监听 `127.0.0.1:8000`。当前默认 CPU 推理，使 GPU 可以顺序训练。本系统没有登录及多人权限功能，未执行公开部署。

## 架构与业务流程

```mermaid
flowchart LR
    UI[React 中文工作台] -->|multipart: 图片 + 模型 ID| API[FastAPI 上传校验]
    API -->|原子入队| DB[(本地 SQLite WAL)]
    API --> Files[SSD 独立任务目录]
    Worker[单后台 worker] -->|逐项领取 / 状态提交| DB
    Worker --> Shared[共享 InferencePipeline]
    Shared --> Registry[严格 ModelRegistry]
    Shared -->|CPU 默认 / CUDA 项目锁| Model[已训练模型或 DCP]
    Worker -->|临时 PNG 原子发布| Files
    API -->|按任务 ID 查询和下载| Files
    UI -->|真实完成项轮询| API
    Report[实际 experiment_summary.json] --> API
```

核心职责对应 `src/dehaze/api/app.py`（HTTP 与图像边界）、`api/config.py`（限制）、`jobs/store.py`（事务与持久状态）、`jobs/worker.py`（受控执行与清理）、`inference/registry.py`（来源和权重验证）、`inference/pipeline.py`（CLI / Web 共用恢复）。前端 `App.tsx` 组织页面和当前任务，`api.ts` 集中请求契约；观察组件不负责提交或调度。模型注册与训练实现在模型模块；Web 没有另一套算法。

每批分配 UUID，每个图片与模型组合另分配 UUID。相同输入选不同模型共享规范化输入，并通过持久 `source_id` 关联同图比较。重试保留来源编号，过期删除路径后仍保留该编号；前端用批次编号与来源编号共同界定当前图像，防止同名文件和不同批次串用结果。SQLite schema 2 为旧库先建立一致性备份，再增加来源列，不移动输入、输出或训练产物。用户文件名只用于显示和下载名称，不用于服务器路径。SQLite 私有路径不直接返回给浏览器；响应中的图片地址只含服务器生成 ID。上传不接受任意服务器文件路径。

## 工作台布局与图像观察

一级导航为“去雾工作台”“任务记录”“模型与方法”“实验分析”。`AppShell` 使用 216 px 左侧导航和 60 px 顶栏，中央剩余空间用于深中性灰画布，右侧 `ProcessingPanel` 为 320 px。工作区 20 px 内边距与间距；操作区内部滚动，底部固定当前主操作。未就绪方法在 `MethodSelector` 内折叠，只有实际可用方法进入可选列表；批量 `ResultFilmstrip` 高 112 px，单张时收起。较窄桌面侧栏收为图标栏，移动视口改为导航抽屉与底部处理面板，关闭后恢复入口焦点并在打开时约束 Tab 导航。服务、设备、保留期与 API 文档放在帮助区域。

`ImageViewer` 提供原图、结果、滑块与并排四种模式。适应窗口根据可用观察区域计算统一比例，100% 表示一个源像素对应一个 CSS 像素；缩放与平移保存同一组源图坐标，两个并排面板共享状态。鼠标滚轮、指针拖动、单指平移和双指缩放使用同一坐标变换。滑块支持鼠标、触摸、左右方向键、Shift 加速、Home / End 边界，44 px 手柄不会在边界完全移出画布。浏览器解码尺寸须与来源记录一致，尺寸或身份不匹配时不开放比较。图片元素没有颜色滤镜、混合模式或透明度处理；浏览缩放不改写导出 PNG。

视觉参数集中在 `styles/tokens.css`，界面为浅中性色、画布 `#252525`、主要操作 `#147D73`，使用本地中文字体回退和可见焦点。`useUploads` 管理预览 URL 与解码监听的创建和释放；`useService` 与 `useResource` 管理可取消请求。离开任务或页面后停止相应轮询，旧响应不能覆盖新任务；同步提交标志防止按钮快速重复触发。任务记录支持实际搜索与状态筛选；模型详情和实验分析读取现有报告，未生成的质量指标不补示例数据。

上传按块写入有上限的任务目录，Pillow 实际解码、检查格式与像素数、校验文件，再执行 EXIF 定向及 RGB 规范化。只支持 PNG、JPEG、WebP；限制单文件 12 MiB、单图 2400 万像素、每批 16 张、最多 4 个模型。损坏图片成为该批失败项，其他图片仍可处理；文件超限或参数非法拒绝整批并清理未提交目录。所有选择模型须已登记可用，否则 409 拒绝，不静默换模型。

## 状态、事务与恢复

```mermaid
stateDiagram-v2
    [*] --> queued: 通过解码和准入
    [*] --> failed: 上传解码失败
    queued --> running: worker 事务领取
    queued --> cancelled: 取消已排队项
    running --> succeeded: 原子发布完成
    running --> failed: 异常 / 超时 / 服务重启
    running --> cancelled: 调用返回后观察取消请求
    failed --> [*]
    cancelled --> [*]
    succeeded --> [*]
```

队列上限为 32 个排队或运行项。`BEGIN IMMEDIATE` 将容量检查和整批插入放在同一事务内，避免两个请求都看到空位后越限；过载为 429。单 worker 同样在事务中领取任务，先写 running 与排队耗时，再执行推理。服务持有本地非阻塞 advisory lock，第二实例不能同时启动模型缓存与 worker。生产入口固定 `workers=1`，不要使用多进程或开发热重载扩展处理并发。

批次状态由逐项状态计算：有 running 则 running；尚有 queued 则 queued；终止后若有失败则 failed；否则有取消则 cancelled；其余 succeeded。`partial_failure` 表示同时存在成功和失败。进度为成功、失败、取消之和，绝不估算神经网络内部完成百分比。

取消请求与实际停止分开持久化。已排队项立刻 cancelled；正在执行的 CPU / GPU 调用不会被强行杀死。调用返回后检查取消，删除临时结果并记 cancelled。超时采用边界检查：单次调用完成后若超过默认 300 秒，结果不发布，任务记 `INFERENCE_TIMEOUT`。因此超时不是抢占式中断，也不保证 300 秒内释放阻塞的计算调用。服务健康与模型可用性分别呈现。

服务重启时 queued 继续处理；遗留 running 标 failed、`SERVICE_RESTARTED`，取消已请求者改 cancelled。系统不自动重跑中断项，用户可手动重试失败项。重试建立新批次并保存 retry_of、attempt，只复制失败输入，每条链最多两次。新批次独立输出，旧结果不覆盖。

输出先写 `.pending.png`，推理正常且没有取消或超时后 `replace` 原子发布，并将元数据提交 SQLite。下载仅允许 succeeded。批量 ZIP 只包含成功图片及 `说明.json`，声明实际成功、失败与总项数。任务文件默认保留 7 天；worker 每 60 秒检查已过期且无活动项的批次。成功删除目录后才标 expired 并清空私有路径；删除失败记录日志、下次重试，不能虚报清理完成。过期记录继续显示，图片地址为空、文件请求 410。

## 运行限制与真实证据

配置集中在 `configs/serving.yaml`。活动 SQLite、锁及用户交互文件在 SSD `storage`；NAS 不运行 SQLite。新任务前检查本地数据盘至少 80 GiB 空闲。队列和单次上传有界，7 天清理控制工作结果保留；正式研究输出和交付归档由项目存储合同另行完成。服务不会读取未知外部路径或自动下载模型。

当前实际可用 DCP 加引导滤波，无需训练权重。七个神经网络结构在正式训练权重未登记时显示不可用。单张 / 批量、部分失败、重试、下载、历史已用本地实际 HTTP 验收；自动功能输入是 scikit-image 内置公共 astronaut 图片上的明确合成雾夹具，不能作为 RESIDE 研究证据。重设计后的实际浏览器还处理 ITS 训练输入 `1000_10_0.74905.png`，仅作系统功能验证，不形成测试集质量结论。`reports/web_acceptance.json` 给出任务 ID、真实耗时、尺寸、输出校验值与共享管线像素一致性。`tests/integration/test_web.py` 的 10 个风险用例验证并发准入、取消、重启、清理、损坏 / 超限图片、ZIP、严格模型可用性、来源持久化、旧库迁移及 DCP 共享管线；前端 17 个风险用例覆盖来源隔离、比较坐标、错误 / 加载语义和关键色彩对比度。神经模型切换和同图多神经模型的实际验收须等真实训练登记后再补充，功能测试替身只在测试文件中使用。
