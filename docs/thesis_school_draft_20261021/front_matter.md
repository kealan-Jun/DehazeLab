# 摘 要

单幅图像去雾需要在有限观测下恢复图像，并通过受控实验检验网络结构的作用。本文保留 AOD-Net 的 K 参数化恢复关系，构建编码器与解码器骨干，在瓶颈处组合多尺度空洞卷积、通道注意力和空间注意力，同时设置独立删除模块与等参数空洞率对照。数据经来源、配对与分组隔离核验后，ITS 包含12,590个训练配对和1,400个验证配对。七个架构分别以三个随机种子独立完成80轮训练，依据验证集选择检查点并冻结协议，在完整500幅 SOTS 室内图像上测试。

Full 的平均逐图 PSNR 为25.408±0.205 dB，RGB SSIM 为0.9279±0.0031，离散程度为三个训练种子的样本标准差；相对普通骨干 B0 的 PSNR 平均提高2.670 dB。删除空间注意力的版本取得25.638±0.171 dB，表明该模块在当前协议下没有稳定收益。本文保留逐图结果、种子波动、失败案例及固定设备成本，未依据最终测试继续调参。工程采用共享推理核心连接命令行、FastAPI 与 React，SQLite 保存任务状态；七个正式神经模型的浏览器下载与同配置 CPU 命令行输出逐字节一致。结果支持当前室内合成雾分布与共同训练预算下的整体改善，真实雾图泛化及完整场景独立性仍需进一步验证。

关键词：图像去雾；多尺度卷积；注意力机制；消融实验

# Abstract

Single image dehazing requires recovering scene appearance from an underdetermined observation and evaluating architectural changes under controlled conditions. This study retains the K-parameterized restoration relation of AOD-Net and constructs an encoder-decoder backbone with multi-scale dilated convolution, channel attention, and spatial attention. Independent module-removal variants and an equal-parameter dilation control are included. After source, pairing, and group-isolation audits, ITS provides 12,590 training pairs and 1,400 validation pairs. Seven architectures were independently trained with three random seeds for 80 epochs. Checkpoints were selected on the validation set, and the protocol was frozen before evaluation on all 500 SOTS indoor images.

Full achieved a mean per-image PSNR of 25.408±0.205 dB and RGB SSIM of 0.9279±0.0031; the spread denotes the sample standard deviation across three training seeds. Its mean PSNR gain over the plain backbone B0 was 2.670 dB. Removing spatial attention achieved 25.638±0.171 dB, indicating no consistent benefit from that module under this protocol. Per-image results, seed variation, failure cases, and device-specific costs were retained without test-driven tuning. A shared inference core connects the command line, FastAPI, and React with persistent SQLite jobs. Browser downloads for all seven formal neural models were byte-identical to corresponding CPU command-line outputs. These findings support an overall improvement under the current indoor synthetic-haze distribution and common training budget; real-haze generalization and complete scene independence require further validation.

Key words: image dehazing; multi-scale convolution; attention; ablation
