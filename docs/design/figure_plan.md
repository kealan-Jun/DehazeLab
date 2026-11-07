# 图表计划与证据要求

| 编号候选 | 回答的问题 | 当前来源 | 生成方式 | 状态 |
|---|---|---|---|---|
| 图4-1 | K估计新骨干各层怎样连接 | src/dehaze/models/backbone.py及M/C/S实现 | scripts/build_design_figures.py，保留SVG和300dpi PNG | 可生成 |
| 图4-2 | 原始AOD五层融合怎样连接 | 作者prototxt及src/dehaze/models/aod_original.py | Mermaid源文件 | 已维护源 |
| 表4-1 | 删除模块改变多少参数 | reports/verification/model_smoke.json及实际模型 | 自动复算，不能代替质量实验 | 实测参数已就绪 |
| 图5-1 | 数据怎样分组及隔离测试 | data/manifests/manifest.jsonl与reports/data_validation.json | scripts/plot_data.py | 完整数据审计与分组已通过 |
| 图6-1 | 请求、任务记录和推理如何交互 | src/dehaze/api、jobs及inference | 精确SVG源 | 可生成 |
| 图6-2 | 持久任务怎样转移状态 | store.py与worker.py及恢复验收报告 | Mermaid与SVG | 可生成 |
| 图6-3 | 用户是否看见真实完成结果 | reports/screenshots/web_result_desktop.jpg | CUA真实页面截图 | DCP功能证据已就绪 |
| 图7-1 | 优化与验证是否稳定 | 冻结21个run的history.jsonl与最后checkpoint历史 | scripts/plot_experiments.py，共同坐标三种子曲线/真实点/均值±样本标准差 | 正式队列执行中，最终图待完整门禁 |
| 表7-1 | 所有方法在完整测试集上的表现 | 冻结22×500逐图CSV、汇总与SHA回执 | scripts/plot_experiments.py，导出种子点与汇总CSV | 等待最终测试 |
| 图7-2 | 消融差异与种子波动是否一致 | 完整每运行500图均值、同seed同sample_id配对Δ | 三种子点、mean±sample std，ddof=1 | 等待重复训练完成及最终测试 |
| 图7-3 | 神经方法与传统方法的开销如何 | 严格finalizer成本JSON与回执 | 参数/Conv2d MAC/GPU延迟/分配显存分面；DCP CPU延迟另图 | 等待正式测量 |
| 图7-4 | 固定规则选出的典型、最大差值与最小差值图怎样 | 全部21身份通过后的冻结seed42权重、真实RGB输入与GT | scripts/plot_experiments.py --execute --qualitative，固定裁剪与色标 | 等待完整最终测试，当前不执行预测 |

已完成的结构和系统图属于实现证据。合成雾功能QA照片属于接口验收素材，不进入RESIDE质量表、失败案例或训练曲线。最终图表编号将在正文插入后固定，并写入reports/evidence_index.csv。

## 最终科研图的共同门禁与来源

`build_reports.py` 保留训练监控、真实history数据索引与标注为验证用途的单次QA图；正式SOTS质量图交给严格的新入口，不再重复画缺少三种子统计的最终柱图。最终图入口要求finalizer成功状态、21个完整80轮正式训练及精确权重SHA、22个评价身份各完整500图、50个清晰原图组各10个雾化版本，且统计和成本回执一致。任一缺失、重复sample_id、修改的CSV/权重/协议或部分结果都会拒绝生成。当前没有正式质量或成本图。

三种子质量图先复算每个运行完整500图的平均逐图PSNR和RGB SSIM，再求三个独立训练种子的均值与样本标准差（ddof=1），同时展示三个真实种子点。误差条表示种子间描述性波动，不是置信区间，不用于自动声称显著性。DCP只评价一次，不复制为三个种子，不填零标准差。配对Δ在同一seed、同一sample_id上计算；清晰原图组依据解码RGB身份，不称为经核实的房间或场景，不把1500个种子图像行视为独立样本。

训练曲线分别展示训练MSE、验证PSNR(dB)、RGB SSIM(无量纲)，只使用已完成且与last checkpoint一致的history记录。三个种子使用不同颜色、标记和线型，另显示逐共同epoch均值及±样本标准差；不平滑、不插值、不补出未执行的验证点。各架构子图采用共同坐标尺度，训练MSE从零起，SSIM为零至一。质量比较使用点图及明确标注的轴范围。

成本采用冻结seed42各架构的真实512×512、batch1、float32、连续NCHW记录，AMP/TF32关闭，20预热、100同步计时。分面展示参数量（千）、Conv2d MAC（十亿）、GPU前向延迟（毫秒）、峰值CUDA分配（MiB）；完整CSV也保留FLOP、吞吐、median/p95、布局和实际设备。延迟图保留100个实际重复点及均值±计时样本标准差，后者与训练种子波动不同。DCP的HWC RGB CPU计时另图，避免将不同设备作为同设备排名；MAC排除池化、激活、插值及恢复公式，分配峰值不称为总显存占用。

## 最终测试前固定的定性规则

机器协议为 `docs/design/figure_protocol.json`，本计划与机器协议的SHA将写入未来独立final freeze。训练snapshot保持原样。每个测试sample_id的选择分数是三个种子的Full−B0配对PSNR差（dB）的算术平均：普通项为按(分数,sample_id)升序排列500项后的第250项（零起索引249，下中位）；最好项为最大差值；最差项为最小差值。极值并列时取sample_id字典序最小项；若三类选中相同图片，保留并注明，不悄悄换样本。即使所有差值都为负，也照实保留“最大差值”和“最小差值”，不把最大差值称为必然改善或绝对质量最佳。

选择分数使用三种子均值，实际并排图片显示各架构冻结best的seed42输出及一次DCP输出，明确标为seed42单模型图片，不称为平均模型效果或集成预测。这些案例由结果规则选取，只用于观察，不能代替全500图汇总或声称是代表性随机样本。只有完整finalizer门禁、权重SHA和float32精度协议通过后才允许重现选中的预测；重现PSNR/SSIM须与冻结逐图CSV相符，否则拒绝发布。

输入、GT与全部方法使用相同RGB像素坐标，保留原尺寸PNG及裁剪前float32 NPY。统一裁剪为归一化[x0,y0,x1,y1]=[0.25,0.25,0.75,0.75]，各边界分别乘完整宽高后向下取整，采用半开像素区间。每个case的实际坐标、sample_id、清晰原图group_id、权重SHA和选择分数写入selection.json。620×460输入的固定框为[155,115,465,345]；不按方法或结果重新寻找“好看”区域。完整图和裁剪图不增加gamma、亮度、对比度、锐化、降噪或其他增强；PNG使用已有裁剪后round255量化。

误差图计算PNG量化前预测与GT的RGB通道平均绝对差，单位为归一化RGB绝对误差，共用viridis、vmin=0、vmax=1，所有方法和三类案例完全相同。它不是逐像素PSNR或SSIM。每个图保存SVG、PDF、300dpi PNG及来源SHA回执，默认宽6.5英寸，所有可见文字至少9pt；论文按该宽度放置，若缩小需重新排版和视觉检查。

## 完成后的执行命令

```bash
# 只核对来源，不生成图片或执行预测
.venv/bin/python scripts/plot_experiments.py --status
# finalizer全部完成后生成完整数值图、真实点CSV和不可覆盖的回执
.venv/bin/python scripts/plot_experiments.py --execute
# 同一完整门禁下重现固定seed42定性病例；当前不可执行
.venv/bin/python scripts/plot_experiments.py --execute --qualitative
```

产物分别位于 `reports/figures/final/<final-freeze-id>/quantitative/` 与 `qualitative/`，临时目录成功后原子发布。重复执行先核对全部来源和输出SHA并跳过；协议或产物改变时拒绝静默覆盖。NAS路径及符号链接遵守实际CIFS来源和sentinel检查，锁仍在本地SSD。临时unit_fixture仅用于风险测试，不进入上述正式图目录或论文结果表。

独立final freeze生成后，本计划与机器协议均保持原字节；此处的阶段状态不再随训练或制图进度更新。后续实际状态与图表索引写入独立报告，防止更新说明文字意外改变已固定的选样规则SHA。已发布图表的输入finalizer状态文件同样保留，重复执行核对该来源，不重写其完成时间。
