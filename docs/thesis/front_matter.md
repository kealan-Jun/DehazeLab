# 中文摘要

单幅图像去雾需要在有限观测下恢复图像，并以受控实验检验结构变化的作用。本课题保留 AOD-Net 的 K 参数化恢复关系，构建编码器与解码器骨干，在瓶颈处组合多尺度空洞卷积、通道注意力与空间注意力，并实现可独立删除模块的版本和等参数空洞率对照。经来源、配对及分组隔离审计，ITS 包含 12,590 个训练配对和 1,400 个验证配对；七个架构各以三个种子独立完成 80 轮训练，按验证集选定权重后冻结，在完整 500 幅 SOTS 室内图像上统一测试。Full 的平均逐图 PSNR 为 25.408±0.205 dB，RGB SSIM 为 0.9279±0.0031，误差为三个独立训练种子的样本标准差；相对 B0 平均提高 2.670 dB。但删除空间注意力的版本取得 25.638±0.171 dB，说明空间注意力在当前协议下没有稳定收益。研究保留全部逐图记录、配对组统计、失败案例与固定设备成本，未根据最终测试继续调参。工程采用共享推理核心连接 CLI、FastAPI 和 React，SQLite 保存任务；七个神经模型的实际浏览器下载与同配置 CPU CLI 输出逐字节一致。结果支持当前数据与预算下的整体改进，同时揭示模块收益的条件性；用户手机验证通过拖动、双指缩放和滑块操作；真实雾泛化与场景独立性仍有明确边界。

关键词：图像去雾；AOD-Net；多尺度卷积；注意力；受控实验；Web 系统

# Abstract

This study builds a K-parameterized encoder-decoder dehazing model with dilated convolution and channel/spatial attention. Seven architectures were independently trained with three seeds for 80 epochs on 12,590 ITS pairs, using 1,400 validation pairs for checkpoint selection. The checkpoints and processing protocol were frozen before testing all 500 SOTS indoor images. Full achieved 25.408±0.205 dB mean per-image PSNR and 0.9279±0.0031 RGB SSIM; the spread is the sample standard deviation across three training seeds. Its paired PSNR gain over the plain backbone was 2.670 dB. Removing spatial attention achieved 25.638±0.171 dB, showing no consistent benefit from that module under this protocol. Per-image results, failure cases and device-specific costs were retained without test-driven tuning. A shared inference core connects CLI, FastAPI and React with persistent SQLite jobs. Browser downloads for all seven neural models were byte-identical to corresponding CPU CLI outputs. These conclusions concern indoor synthetic haze; real-haze generalization and independent scene identities remain unverified. Physical touch gestures were separately accepted by the user on a real phone.

Keywords: image dehazing; AOD-Net; dilated convolution; attention; reproducibility; web application
