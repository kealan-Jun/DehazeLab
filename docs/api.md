# API 契约

本地服务 `http://127.0.0.1:8000`。自动生成的交互文档在 `/docs`，机器契约在 `/openapi.json`。API 未设计为公网多用户服务。请求使用模型 ID 和批次 / 项目 ID，不接受服务器文件路径。

| 方法 | 路径 | 输入与输出 |
|---|---|---|
| GET | `/api/health` | 服务、worker、模型及神经权重就绪状态、设备、保留期、retry_limit 和上传 / 队列限制 |
| GET | `/api/models` | 实际注册项、available / reason、架构、run_id、权重 SHA256；排除私有 checkpoint 路径 |
| GET | `/api/reports` | 已实际生成的 experiment_summary.json 等允许报告；模型 / 评价 / 开销以其实际内容为准，没有报告则 pending |
| POST | `/api/jobs` | multipart 重复 `files` 文件与重复 `model_ids` 字符串；202 返回批次 |
| GET | `/api/jobs` | 最近 100 批，按提交时间倒序 |
| GET | `/api/jobs/{batch_id}` | 批次与逐项真实状态 |
| POST | `/api/jobs/{batch_id}/cancel` | 保存取消请求；排队立即停止、当前调用返回后生效 |
| POST | `/api/jobs/{batch_id}/retry` | 202 新批次，仅失败项；重试链最多 2 次 |
| GET | `/api/items/{item_id}/input` | 已正确解码的规范化 RGB PNG |
| GET | `/api/items/{item_id}/output` | 已成功发布的去雾 PNG |
| GET | `/api/items/{item_id}/download` | 同一成功 PNG，附下载文件名 |
| GET | `/api/jobs/{batch_id}/download` | 成功结果子集 ZIP 与说明，不包含失败项 |

批次字段为 id、created / expires（Unix 秒）、expired、attempt、retry_of、status、total、completed、succeeded、failed、cancelled、partial_failure、items。逐项含 id、source_id、filename、model_id、status、width / height、created / started / finished、cancel_requested、error_code / error_message、公开 metadata、queue / decode / write 秒数、input / output / download URL。metadata 只开放模型身份、来源、尺寸、设备、计时与处理协议，不泄漏内部临时输出路径。完整类型见 OpenAPI 和 `frontend/src/api.ts`。

`source_id` 是服务器生成并持久保存的输入身份。同批相同输入的不同方法共享该值，失败重试继承它，文件过期后不改变。不同批次可能因重试保留同一 source_id，前端组合 batch.id 与 source_id 界定当前来源，不能按文件名合并。比较还检查每项尺寸和浏览器实际解码尺寸。SQLite schema 2 的添加列迁移不改变现有 API 地址或文件内容。

错误格式为 `{"error":{"code":"...","message":"..."}}`；字段验证由 FastAPI 标准 422 返回。常见状态：413 FILE_TOO_LARGE；422 BATCH_LIMIT / MODEL_LIMIT；409 MODEL_UNAVAILABLE / RETRY_LIMIT / NO_FAILED_ITEMS / RESULT_NOT_READY；429 QUEUE_FULL；507 STORAGE_LOW；404 JOB_NOT_FOUND / ITEM_NOT_FOUND / FILE_NOT_FOUND；410 RESULT_EXPIRED。上传内容损坏或像素超限成为逐项 INVALID_IMAGE，不阻塞同批其余合格图片。推理异常在 worker 边界转为失败并记录完整服务日志；公开错误消息长度有界。

示例（项目根目录，实际功能夹具路径）：

```bash
curl -F 'model_ids=dcp_guided' -F 'files=@/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/web_qa/qa_only_astronaut_synthetic_haze.png' http://127.0.0.1:8000/api/jobs
curl http://127.0.0.1:8000/api/models
```

不要在 API URL 或表单中传 checkpoint、input_path 或服务器绝对路径。新模型由管理员正式训练后经 `ModelRegistry.register` 严格登记，普通用户只能选择注册 ID。
