# DehazeLab 学习与复现手册

本说明连接代码、数据、训练、正式评价和澄景系统。2026年10月15日，21次正式80轮训练、22个评价身份各500图测试与成本测量已完成并核验，七个神经模型的真实浏览器下载与CPU CLI/API逐字节一致。结果冻结后没有按测试集继续调参。随机张量夹具、smoke_only预跑与系统验收素材仍不能作为正式质量结果。

## 1. 学习路线与代码入口

先完成下表中的阅读和练习，再阅读答辩问答。每一步都应能用自己的语言解释“输入是什么、输出是什么、如何证明它正确、哪些结论仍不能推出”。

| 顺序 | 学习内容 | 项目入口 | 完成标志 |
| --- | --- | --- | --- |
| 1 | Python 文件、容器、函数与异常 | src/dehaze/config.py、data/dataset.py | 能读一条 JSONL 清单并说明异常为何应停止 |
| 2 | NumPy、RGB、尺寸、类型与范围 | data/dataset.py、inference/pipeline.py | 能区分 HWC、CHW、BCHW 和 0—255、0—1 |
| 3 | PyTorch 模块、张量、自动微分 | models、training/trainer.py | 能解释一次前向、反向和优化更新 |
| 4 | 雾成像、DCP、AOD 的 K | models/dcp.py、aod_original.py | 能推导恢复式，说明 K 的范围与限制 |
| 5 | 编码器—解码器、M/C/S | backbone.py、multiscale.py、attention.py | 能画出实际连接，说明消融改变了什么 |
| 6 | 数据身份、训练预算与恢复 | reports/data_validation.json、training、docs/experiments | 能区分清单、run、best、last 和训练/测试冻结 |
| 7 | 指标、统计、成本与失败分析 | metrics、evaluation、最终评价协议 | 能说明数字的样本单位、处理规则和耗时范围 |
| 8 | Web 使用、队列与复现 | docs/user_manual.md、api、jobs、frontend | 能完成真实上传、下载和失败定位，避免结果串用 |

Python 基础要求是理解列表、字典、元组、循环、函数参数、类和上下文管理器。例如一条样本记录是字典，hazy_path 是键，路径是值；一行 JSONL 对应一个样本，不能把整文件当一个 JSON 数组读取。`with Image.open(...)` 管理资源，`raise ValueError(...)` 将错误输入与正常结果分开。异常并不等于程序“不完整”：尺寸错误、来源未审计和缺少权重必须使流程失败，继续运行反而会制造无效证据。

路径用 pathlib.Path 表达，文本显式采用 UTF-8。相对路径由当前工作目录解释，命令均在项目根目录执行。修改配置前先分清它是新实验的输入还是已冻结运行的来源；后一种情形不能回写参数后继续称为同一实验。JSON/YAML 的可读性不代表可以随意改 verified_real、succeeded 等状态字段，它们必须来自实际验收。

## 2. 图像数值与张量基础

RGB 图像的三个通道分别表示红、绿、蓝。Pillow 转换后，NumPy 通常得到 `[H,W,3]` 的 HWC 数组；神经模型使用 `[B,3,H,W]` 的 BCHW 张量。单图 CHW 张量增加一个批量维度才成为 BCHW。`transpose(2,0,1)` 改变维度顺序，不是旋转图像；`.copy()` 在翻转产生负步长时建立 PyTorch 可接受的连续数组。项目输入为 float32、RGB、0—1，由 uint8 除以 255 得到，不采用 BGR、不减 ImageNet 均值、不任意缩放整图。

理解 shape、dtype、device 是排查错误的第一步。相同 shape 仍可能表示不同颜色空间；同为浮点也可能量纲不同；CPU 张量与 CUDA 模型不能直接混算。逐元素乘法 `*` 与矩阵乘法不同，AOD 恢复中的 `K*I` 是同位置同通道相乘。`torch.cat(...,dim=1)` 拼接通道，要求其他维度一致；注意力的 `[B,C,1,1]` 或 `[B,1,H,W]` 权重通过广播作用于整张特征图。可结合 [PyTorch 官方张量教程](https://docs.pytorch.org/tutorials/beginner/basics/tensorqs_tutorial.html)练习维度、设备与 NumPy 共享内存；在线教程可能比本项目锁定的 2.8.0 更新，运行接口以本环境和代码为准。

配对监督要求有雾图和清晰图逐位置对应。项目对同一对图共享随机裁块坐标和水平/垂直翻转。若分别随机裁块，网络收到的目标就不是输入位置的清晰版本；训练损失仍可能下降，却失去正确任务含义。训练块为 256×256；验证和测试保留完整原尺寸。小图训练补齐使用两图相同的 reflect 规则，极窄图回退到 edge。公开审计数据实际为 620×460，Web 用户图片则可能有奇数尺寸或 EXIF 旋转，因此推理必须记录定向后的尺寸并保持一致。

## 3. PyTorch 前向、反向与优化

`nn.Module` 管理参数与子模块，`forward` 定义计算，`state_dict` 保存可训练参数。`model(x)` 会调用 forward；`predict_k(x)` 则是本项目用于检查恢复参数的接口，不是最终 RGB 图像。参数的 `requires_grad` 允许自动微分记录依赖关系，`loss.backward()` 计算梯度，`optimizer.step()` 更新参数。梯度默认累加，所以在正确的更新边界清零；`.detach()` 或在训练前向使用 inference_mode 会切断学习路径。`model.eval()` 切换模块的运行模式，`torch.inference_mode()` 禁用求导，它们解决不同问题。自动微分可参考 [PyTorch 官方 autograd 教程](https://docs.pytorch.org/tutorials/beginner/basics/autogradqs_tutorial.html)。

下面练习只在 CPU 运行，不写权重、不访问 SOTS、不做研究训练。随机张量用于检查接口和公式，不能解释为去雾数据。保存为临时 Python 文件后用 `.venv/bin/python 文件名.py` 运行，也可交互执行。

```python
import torch
from dehaze.models import create_model, restore_from_k

torch.set_num_threads(1)
torch.manual_seed(42)
image = torch.rand(1, 3, 33, 35)
identity = restore_from_k(image, torch.ones_like(image))
assert torch.allclose(identity, image, atol=1e-7)

model = create_model("full")  # 仅构造结构；这里没有正式训练权重
restored = model(image)
assert restored.shape == image.shape
assert torch.isfinite(restored).all()
loss = torch.nn.functional.mse_loss(restored, image * 0.5)
loss.backward()
assert all(p.grad is not None for p in model.parameters())
assert all(torch.isfinite(p.grad).all() for p in model.parameters())
print("CPU 结构练习通过；没有生成研究成绩或注册权重")
```

可进一步打印各层 shape，说明 e2/e3 为什么下采样，d2/d1 为什么要与跳跃特征拼接。梯度存在且有限只证明通路可训练；还应检查活动组件梯度范数非零，项目 gradient_audit 正是这样做。一次下降的练习损失既不证明泛化，也不证明模型比对照好。

## 4. 雾成像与传统去雾

常见散射表达为 `I(x)=J(x)t(x)+A(1−t(x))`，其中 I 是观测图，J 是待恢复图，t 是透射率，A 是大气光。若用距离 d 表达均匀介质，可写 `t=exp(−βd)`。仅凭一张 I 不能唯一确定 J、t、A，方法必须引入先验或数据分布。这个模型帮助理解对比度下降，但不能完整描述相机饱和、夜间多光源和复杂非均匀散射。

暗通道是局部窗口内各 RGB 通道的最小值，记为 `D(I)(x)=min_{y∈Ω(x)}min_c I^c(y)`。本项目从暗通道最大的一小部分像素中选取 RGB 总亮度最大的候选作为 A，粗透射率为 `t̃=1−ωD(I/A)`，再用灰度引导滤波细化。恢复为 `J=(I−A)/max(t,t0)+A`，t0 防止小分母过度放大。

实际固定参数是窗口 15、ω=0.95、候选比例 0.001、t0=0.1、引导半径 40、epsilon=0.001；半径 40 对应 81×81 盒式窗口。暗通道腐蚀边界使用 replicate，引导均值使用 reflect。引导滤波在局部令输出与引导图呈线性关系，通过协方差和方差计算 a、b，再平均系数恢复输出。本实现应称“DCP 加灰度引导滤波”，不能称逐项复现原始 soft matting。天空、白色物体和明亮表面可能不满足暗通道假设，A 和 t 的误差也会造成偏色、光晕或细节失真。

## 5. AOD 恢复式与原始网络

将散射恢复关系合并可写为未加激活的代数结果 `J_pre=K·I−K+1=1+K·(I−1)`。逐通道在 I≠1 时，相应 K 可表达为 `(J_pre−1)/(I−1)`；它是合并恢复参数，不能直接解释为透射率、深度或物理大气光。`K=1` 时 J_pre=I，是检查符号和常数偏置的独立性质。固定输入 I，代数值对独立变量 K 的偏导为 `∂J_pre/∂K=I−1`。原始 AOD 的实际训练输出为 `J_AOD=ReLU(J_pre)`，还需乘以激活掩码 `1[J_pre>0]`；在零点采用 PyTorch ReLU 的零梯度约定。新骨干未对 J_pre 添加该最终激活，传到参数仍须继续应用 K 预测网络的链式导数。这不是整个网络对输入或参数的完整导数。I 接近 1 时该直接因子较小，I 精确为 1 时两种恢复输出恒为 1，是参数化的表达限制。

本项目原始 AOD-Net 对照按作者 Caffe 图实现五层，输出通道均为 3，卷积核依次 1/3/5/7/3。连接是 `x1→x2`、`cat(x1,x2)→x3`、`cat(x2,x3)→x4`、`cat(x1,x2,x3,x4)→K`，每层后有 ReLU，恢复后还保留作者 final ReLU，无上界截断。未加入 PONO。结构见 reports/figures/design/aod_original.png，来源固定在其 sources JSON；理论背景见 [AOD-Net 原论文](https://arxiv.org/abs/1707.06543)。

新骨干用 Softplus 输出 K：`log(1+exp(z))`，非负且无固定上界。不能改成 Sigmoid 将 K 强制压到 0—1，因为较暗 J 对应的 K 可能大于 1。输出头小权重、偏置初始化为 `log(exp(1)−1)`，令初始 K 接近 1。新骨干 J 在 MSE 前不再裁剪，评价和保存时统一 clip 到 0—1。K 非负仍带来约束：对 0—1 输入 J 不会超过 1，但可能小于 0；输出裁剪会损失该范围外的信息，不能把输出合法范围当作物理正确性的证明。

## 6. 新骨干、多尺度与注意力

编码器使用两层卷积块，通道为 3→16→32→64，后两级首卷积 stride=2。解码器双线性插值到对应 e2/e1 的实际尺寸，再拼接跳跃特征，64+32→32、32+16→16，最后 3×3 头输出三通道 K。插值采用 align_corners=False，显式以记录的特征尺寸为目标，所以奇数宽高也恢复为输入尺寸。B0 与 Full 共用这一骨干，区别在瓶颈模块。

M 是并行空洞卷积：64 通道分别进入三个 3×3 分支，各输出 16 通道，空洞率为 1/2/4；48 通道拼接后通过 1×1 卷积融合回 64。单分支在瓶颈网格的有效核宽 `1+(3−1)d` 是 3/5/9，不能把它直接当整网在原图上的完整感受野。M 扩展采样布局，同时可能带来稀疏采样与边界影响。

C 先对空间平均池化和最大池化，用共享 `64→8→64` 的 1×1 MLP 相加后 Sigmoid：`Mc=σ(MLP(AvgPool(F))+MLP(MaxPool(F)))`，输出 `[B,64,1,1]`，再逐通道相乘。S 对通道平均/最大池化，拼成两个通道，7×7 无偏置卷积后 Sigmoid：`Ms=σ(Conv7×7([Avg_c(F);Max_c(F)]))`，输出 `[B,1,H,W]`，逐位置相乘。实际顺序为 `S(C(M(F)))`。这是 CBAM 通道/空间机制的具体采用，不能描述为 Transformer 自注意力；方法背景见 [CBAM 原论文](https://arxiv.org/abs/1807.06521)。权重可视化只描述模型门控，不自动证明因果解释。

| 模型 | M | C | S | CPU 实例化复算参数量 | 比较目的 |
| --- | --- | --- | --- | ---: | --- |
| aod_original | 作者原有融合 | — | — | 1,761 | 原始结构对照 |
| b0 | 无 | 无 | 无 | 118,691 | 新骨干基线 |
| full | 1/2/4 | 有 | 有 | 150,717 | 完整新增模块 |
| without_m | 无 | 有 | 有 | 119,885 | 删除 M 并独立重训 |
| without_c | 1/2/4 | 无 | 有 | 149,621 | 删除 C 并独立重训 |
| without_s | 1/2/4 | 有 | 无 | 150,619 | 删除 S 并独立重训 |
| dilation111 | 1/1/1 | 有 | 有 | 150,717 | 保持 M 参数量比较采样布局 |

参数量来自当前 create_model 的实际复算，只是结构属性，不是训练或质量成绩。原始 AOD 本身已有多尺度融合，不能说“无多尺度的 AOD 与多尺度 Full”来归因。Full 对原始 AOD 的差异包含骨干与容量；Full 对 B0 的差异包含新增模块组；逐模块删除反映其在其他模块存在条件下的变化，并非普遍独立贡献。每一版必须独立初始化训练，不能在 Full 已训练权重上关闭模块就称正式消融。

## 7. 数据审计与正式训练协议

清单使用 verified ITS 训练/验证，SOTS-Indoor 只作最终测试。实际是训练 12,590 对/1,259 个清晰原图组，验证 1,400 对/140 组，测试 500 对/50 组。ITS 同一清晰图的十个合成雾版本必须留在同一集合，划分种子 42。以 decoded RGB 内容身份检查跨集合清晰图交集，比只看文件名更可靠；缺少房间/序列映射时仍不能声称场景完全独立。来源等级 vetted_mirror_verified 有公开镜像发布 SHA、作者中央目录 CRC/大小对照和逐图审计，但 CRC32 不等于官方原档案密码学证明；详见 docs/data.md。

共同预算已在 `docs/experiments/training_budget_freeze.json` 冻结：7 架构×种子 42/123/2026，共 21 个从头训练；80 轮、batch 4、256 图块、Adam lr=1e-4、cosine 80 轮、CUDA AMP、4 个数据加载进程、累积 1。`drop_last=true` 每轮随机打乱后使用 12,588 对、丢弃最后 2 对，计划每轮 3,147 次优化器尝试，AMP 溢出跳步另记，因此 completed_updates 不可用计划数代替。

MSE 是所有输出元素的平方误差均值。它方便稳定监督，但偏向像素重建，不能单独表示感知质量或真实照片可信度。验证保持完整 1,400 幅，轮次固定为 1、5、10、…、80，记录 PSNR/SSIM；以平均逐图 PSNR 严格提高时保存 best，平局保留较早轮，不依据 SOTS 改预算、不提前停止。80 轮是统一资源预算，不是已经证明收敛或最优。Full 完整数据一轮预跑曾测得训练约 161.08 秒、验证约 159.19 秒，标记 smoke_only；按此线性推算全部运行约 90.96 小时只是粗估，架构、IO 和 GPU 共存负载会改变耗时。

AMP 用自动混合精度减少部分计算资源，GradScaler 缩放损失并处理溢出；它不保证全部算子同一种精度。梯度审计在反向、unscale 后进行。正式评价另采用 float32 并关闭 AMP/TF32，不能将训练速度与该评价协议直接混为一谈。固定种子覆盖 Python、NumPy、PyTorch、CUDA 和 DataLoader，确定性设置有 warn_only，因此也不承诺不同硬件与版本逐位相同。

## 8. 运行记录、恢复与最终测试门禁

每次训练有独立 run_id，目录包含 config.json、provenance.json、status.json、history.jsonl、梯度审计及 best.pt、last.pt。best 是声明验证轮中的最优权重；last 是最近完整 epoch 的可恢复状态，不能互换用途。last 包含模型、Adam、调度器、AMP scaler、随机状态、数据加载生成器、轮次、更新/跳步和已完成历史。恢复校验架构、配置 SHA、清单 SHA 和 epoch_boundary；中断轮从上一个完整边界重做，不声称逐 batch 精确恢复。

正式队列使用本地 SQLite 和 GPU advisory lock 串行执行，源码快照与 formal_runner.pyz 在训练启动前冻结。后续页面或文档编辑不会改变它。当前队列位置是 `/srv/sentinel-data/LocalWorkspaces/DehazeLab/formal_experiments.sqlite3`，只读状态 JSON 和日志在同一目录。配置不同、缺少 last 或检查点身份不符时停止，不静默替换成新结果。

训练预算冻结与最终测试冻结是两件事。最终入口必须先验收精确的 21 个正式成功运行、80 轮完成记录、best/last SHA、选权轮清单和源码身份，再创建独立 `docs/experiments/freeze.json`。每个神经运行以 `model_id@run_id` 寻址，逐一绑定架构、种子、配置与清单 SHA、具体 best/last 权重，不能用每架构的展示默认项替代三个种子的身份。SOTS 每个评价身份完整覆盖同一 500 个 sample_id，7 个神经架构的 21 个运行加 DCP 共 22 个评价身份，并非 22 种架构。结果按身份原子提交并带覆盖和哈希回执；部分完成只能报告 partial，不能生成完整排名。恢复验证已提交结果后跳过，未提交身份重做，避免覆盖已有证据。该门禁在队列未完成时曾真实拒绝测试；如今全部21项通过，三种子完成结果及最终测试身份已冻结，22项各500图的实际文件已核验。

## 9. PSNR、SSIM、统计与成本

归一化 RGB 的 `MSE=mean((Ĵ−J)^2)`，`PSNR=10log10(1/MSE)`，单位 dB，越高表示本协议下像素误差越小，MSE=0 时为无穷大。项目先对每张完整图计算 PSNR，再作图像算术均值；`mean(PSNR_i)` 不等于把所有像素拼起来或先平均 MSE 再取对数。代码保留不同汇总字段，主指标使用 mean_per_image_psnr。

SSIM 比较局部均值、方差和协方差，可表达为 `(2μxμy+C1)(2σxy+C2)/((μx²+μy²+C1)(σx²+σy²+C2))`。实际使用 scikit-image RGB 逐通道二维处理、data_range=1、Gaussian sigma=1.5、11×11、总体协方差、K1=0.01/K2=0.03，窗口均值处理排除五像素边界。该协议与已检查的 RESIDE MATLAB 2017 RGB 三维平滑/边界均值不同，不能拿论文公开成绩作本项目同协议对照。评价在 PNG 量化前的 clip 浮点输出上计算，显示文件再四舍五入到 uint8；只评价保存 PNG 会引入另一层量化。

完成后每个训练种子先得到 500 幅逐图均值，再在 3 个独立训练种子上报告均值与样本标准差（ddof=1）。DCP 实际评价一次，不能复制三份冒充重复训练。配对 Δ 在同 seed、sample_id 上相减，并补充 50 个清晰原图组内十种雾的均值，不能把 1,500 行当成 1,500 个独立样本。三个种子和五十组也不自动带来显著性；未执行适当统计检验时不说“显著提升”。失败图可以按事先固定规则或明确的指标排序取样，必须注明选择依据，不能只展示最有利案例。

最终入口声明的质量与成本推理采用 float32，关闭 AMP、cudnn TF32 和 matmul TF32，实际设备与线程随产物记录；这不同于训练的 CUDA AMP，也不宣称训练期验证另套了同一 TF32 配置。成本固定为 `[1,3,512,512]` NCHW 连续张量，20 次预热、100 次同步计时，报告 mean/median/p95 和吞吐，按 7 个架构的主种子 42 运行加 DCP 测量，不把 21 个质量评价身份误写成 21 份独立成本重复。GPU 异步执行必须同步，否则测到的可能只是调度时间。卷积 MAC 由实际前向 hook 统计，约定 FLOP=2×MAC，不包含激活、池化、插值和恢复；峰值 CUDA allocated 不等于整卡总显存。DCP 用 CPU/HWC，其成本范围应单独说明。benchmark 常量张量只作成本探针，不能当质量样本。Web metadata 的时间可能含冷加载并另记写文件时间，也不等于预热 forward latency。上述是已准备的最终协议，当前没有正式成本数值。

## 10. Web 操作与可解释状态

按 docs/user_manual.md 使用澄景的四个入口。工作台上传 PNG/JPEG/WebP，右侧选可用方法，固定底部按钮开始；桌面为 216 px 导航、320 px 面板和深灰画布，移动端用抽屉与底部面板。原图、结果、滑块、并排观察共用源图坐标，100% 是一源像素对应一 CSS 像素，不保证对应一物理屏幕像素。Home/End 和方向键调滑块；缩放平移只影响浏览，不改下载 RGB。source_id、batch_id 和解码尺寸共同防止同名文件或上一任务结果串用。

默认每批 16 张、最多 4 方法、每张 12 MiB/2400 万像素；服务再次解码校验，不能凭扩展名或前端提示放行。队列容量 32 个未完成“图像×方法”项，不是 32 批。queued、running、succeeded、failed、cancelled 分别是等待、计算、成功、失败、取消；进度按终态项计数，不猜测网络内部百分比。运行中取消是合作式，当前调用返回后停止后续项；300 秒超时同样在计算返回后判定，不提供硬抢占。重启时等待项可续，运行中断项真实失败。

损坏图逐项失败，批次成功项仍可下载。整批 ZIP 入口不依赖当前选中图是否成功，内含成功 PNG 和说明文件；失败重试产生新批次，默认链上限两次，成功项不重复处理。结果保留七天，真实清理成功后图片 410，记录继续保留；历史接口目前返回最近 100 批。网络断开时重要动态状态显示未确认，缓存设备注明上次连接。无清晰参考的用户上传没有 PSNR/SSIM；模型页与实验页从真实注册/报告取值，未生成的正式结果保持空状态。

## 11. 本机复现命令与使用顺序

以下命令是操作入口，不代表此刻已经全部执行成功。当前已有正式训练队列与主服务时，先读状态，不重复启动进程。学习者可执行 CPU 练习、只读状态和功能检查；正式训练/最终测试应沿用已冻结入口和同一环境。

```bash
cd /home/x1/文档/ChatGPT/DehazeLab
.venv/bin/python -c "import torch; print(torch.__version__); print(torch.cuda.is_available())"
.venv/bin/python -m json.tool /srv/sentinel-data/LocalWorkspaces/DehazeLab/formal_queue_status.json
.venv/bin/python scripts/finalize_experiments.py --status
```

`--status` 读取就绪条件并更新 readiness 报告，不进行 SOTS 推理；未完成状态是正常门禁结果。当前完整版本记录在 reports/environment.json，本机 Python 3.10.12、PyTorch 2.8.0+cu128、RTX 3090 Ti，驱动报告的支持版本与 PyTorch 内置 CUDA 12.8 需分别描述。新建环境时先保证本地 SSD 位置，使用锁文件；本机已存在的环境不需要重复安装。

```bash
UV_PROJECT_ENVIRONMENT=/srv/sentinel-data/LocalWorkspaces/DehazeLab/.venv \
UV_CACHE_DIR=/srv/sentinel-data/LocalWorkspaces/DehazeLab/uv-cache \
uv sync --locked --group dev
```

数据重新准备需要现有受核验 source_spec 指向实际已取得数据，并遵守 NAS 挂载与 sentinel 校验；它会生成新的审计/清单，不在活跃冻结训练期间覆盖现有证据。入口是 `.venv/bin/python scripts/prepare_data.py --spec data/source_spec.json --output data/manifests --reports reports`。完整来源与重新下载参数见 docs/data.md，不把失效的官方链接视为下载完成。

DCP 不依赖训练权重，CLI 与 Web 使用同一 pipeline。将下例 INPUT 换成真实可读图片，OUTPUT 放在本项目有界 SSD QA/cache 或用户指定位置；模型 metadata 会输出真实尺寸和耗时。

```bash
.venv/bin/python scripts/infer.py --model dcp_guided \
  --input /absolute/path/input.png \
  --output /srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/web_qa/my_dcp.png \
  --device cpu
```

新实验单独训练入口为 `scripts/train.py --config configs/full.yaml`，该例是新增运行，不是当前冻结队列的恢复方式。当前正式队列若确实中断，应由运行负责人核实进程已退出，再沿用冻结快照启动器；启动器会验证源码/预算 SHA，拒绝还活着的重复队列：

```bash
.venv/bin/python scripts/launch_formal_queue.py \
  --snapshot /srv/sentinel-data/LocalWorkspaces/DehazeLab/source_snapshots/dehazelab-training-budget-20261012-v1 \
  --resume
```

单运行恢复需要 `.venv/bin/python scripts/train.py --config 对应配置.yaml --resume /absolute/local/run/last.pt`，只用于与同一 run 精确匹配的配置，不能与在跑队列并发重复。最终全部就绪后用统一 finalizer，而不绕过门禁直接拿不齐的模型做 SOTS：

```bash
.venv/bin/python scripts/finalize_experiments.py --execute --resume
.venv/bin/python scripts/build_reports.py
```

本地 Web 在未启动时构建并启动，FastAPI 同源提供前端，地址为 http://127.0.0.1:8000。它默认 CPU 单工作进程，与训练 GPU 分开；若以后选择 CUDA 则共享项目 GPU 锁。不要在服务占用相同存储时启动第二个服务；8012 是隔离 QA 配置，与主数据库独立。

```bash
cd frontend
npm ci
npm run build
cd ..
.venv/bin/python scripts/serve.py --config configs/serving.yaml
```

## 12. 验证、故障定位与学习自测

先验证对当前修改有意义的范围，命令输出与回执才是证据。下列检查不执行正式训练；个别工程测试构造的图片、权重或 CSV 只在测试临时目录中，不代表正式产物。

```bash
.venv/bin/pytest tests/test_models.py tests/test_metrics.py tests/test_data.py
.venv/bin/pytest tests/test_training.py tests/test_queue.py tests/test_finalization.py
.venv/bin/pytest tests/integration/test_web.py
cd frontend
npm test
npm run build
npm run lint
```

Web 最新检查包含 10 个后端风险用例和 17 个前端用例；该数量只指 Web 范围，不称整个项目全部检查。严格 TS/Vite、ESLint 等回执见 reports/frontend_redesign_checks.log，模型及最终入口风险检查另见 reports/verification/finalization_core_tests.log、finalization_mypy.log，不能把工程回归当 SOTS 质量通过。真实 DCP CLI/API 输出相等、SQLite 身份迁移、真实取消/过期/断网与浏览器证据见 docs/web_acceptance.md、docs/frontend_redesign_acceptance.md 和根任务最终浏览器报告。自动坐标测试不替代硬件触摸验收，DCP 系统成功也不替代神经模型加载和完整质量验收。

出现非有限 loss 时，先核对范围、配对、梯度与 AMP 日志，不改状态掩盖异常；没有有效权重时查 registry 来源而不是随机初始化；来源或清单哈希不同应重新审计并创建新运行；CUDA 占用时查本项目锁，不结束其他项目进程；图片 410 说明结果已过期，应重新上传；队列 429 等待容量释放；空间 507 应按存储契约归档和核验，而不是提高上限。

环境、活跃 SQLite、当前权重与锁保持在本地 SSD，有效下载期内的 Web 任务文件也保留在本地 storage_root，不自动逐项即时迁移 NAS；长期研究历史和交付归档另使用经过 CIFS 来源和 host sentinel 核验的 NAS。缓存上限 40 GiB，系统/数据盘分别留 50/80 GiB；不驱逐活跃任务或训练数据，不在未挂载 NAS 目录建立替代文件。归档复制后须核验内容再回收，不能把“有文件路径”当作存储身份证明。

完成学习后，应能独立回答：为何同名图不能作为身份？为什么 K 不用 Sigmoid？删除模块为何必须重训？为何 500 个雾图不等于 500 个独立原图？为何一轮 validation 不是最终测试？为何 API 耗时不等于预热 latency？为何程序通过测试仍不能声称性能提升？如果任何答案只引用“模型更先进”或“图像更清晰”，应回到代码、协议和实际证据重新解释。答辩准备继续阅读 docs/defense_qa.md；完整研究结论须等待真实训练、最终评价、成本和失败分析全部完成。


## 13. 读取本次正式实验

先读取 reports/verification/final_results_audit.json，确认21次训练与22×500覆盖，再看 reports/verified_result_table.csv 和冻结目录下的 statistics/seed_statistics.json。Full为25.408±0.205 dB、0.9279±0.0031 RGB SSIM；±是3次训练的样本标准差，不是500图的标准差。B0为22.738±0.143 dB，配对Full−B0为2.670±0.306 dB。理解“先对500图求每run均值，再汇总3个run”，比只记一个提升数字更重要。

without S为25.638±0.171 dB，比Full均值高0.230 dB。删除M和等参数空洞率的差值更小，且一个种子为负。练习时逐项读三个差值，解释为什么不能说所有模块都有效，也不能改名把without S当成原先Full。Full−B0在跨种子平均后有48/500图为负；固定失败案例1430_3.png平均退化2.384 dB。查 selection.json，区分选图依据的三种子平均差与显示的seed42单模型预测。

成本表采用seed42、512×512、float32、AMP/TF32关闭、20预热与100同步重复。Full的GPU前向中位3.579 ms，P95为8.617 ms；DCP CPU中位20.867 ms。它们不是网页端到端耗时，也不能直接计算跨设备加速比。原始计时数组和CUDA分配峰值均可追溯，不能把整卡显示的显存当成本模型占用。

七个神经模型已真实通过网页选图、提交、比较和下载。查看 reports/verification/neural_web_runtime.json，可把每个方法的run_id、权重SHA与冻结seed42记录逐一对应，再核对PNG SHA。此前工具不能产生硬件触摸；现由用户手机实测反馈全部通过；鼠标键盘和响应式视口通过不能替代这一项。阅读结果时保持结论和局限并列，不再把已经完成的实验称为待执行计划。


用户实机补充验收：2026年10月15日，用户在手机上对单指拖动、双指缩放及滑块对比反馈“全部验收通过了”。记录为用户报告的真实手机验收，不是自动生成手势，不扩大到所有设备。
