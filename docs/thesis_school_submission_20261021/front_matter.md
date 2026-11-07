# 摘 要

单幅图像去雾需要兼顾不同范围的雾化影响与局部细节恢复。本文保留AOD-Net的K参数化恢复关系，构建编码器与解码器骨干，在瓶颈处组合多尺度空洞卷积、通道注意力和空间注意力，并设置删除模块及等参数空洞率对照。ITS按清晰原图分组划分为12,590个训练配对和1,400个验证配对。七个架构分别以三个随机种子训练80轮，根据验证集选择检查点，随后在完整500幅SOTS室内图像上统一测试。

完整模型Full的平均逐图PSNR为25.408±0.205 dB，RGB SSIM为0.9279±0.0031，其中离散程度为三个训练种子的样本标准差；相对普通骨干B0，PSNR平均提高2.670 dB。通道注意力取得较一致的条件性收益，多尺度与等参数采样布局的差值未在全部种子上保持同向。删除空间注意力的版本达到25.638±0.171 dB，表明该模块未取得预期的稳定收益。Full在RTX 3090 Ti、512×512输入及FP32条件下的前向中位延迟为3.579 ms。本文还采用FastAPI、React和SQLite实现去雾原型，完成正式权重调用、批量任务及结果比较，网页输出与同配置CPU命令行结果一致。实验支持当前室内合成雾分布与共同预算下的整体改善，真实雾图泛化仍待验证。

关键词：图像去雾；多尺度卷积；注意力机制；消融实验

# Abstract

Single image dehazing requires handling haze at different spatial scales while preserving local details. This study retains the K-parameterized restoration relation of AOD-Net and builds an encoder-decoder backbone with multi-scale dilated convolution, channel attention, and spatial attention at the bottleneck. Module-removal variants and an equal-parameter dilation control are included. ITS is split by clear-image identity into 12,590 training pairs and 1,400 validation pairs. Seven architectures are trained independently with three random seeds for 80 epochs. Checkpoints are selected on the validation set before evaluation on all 500 SOTS indoor images.

The complete model, Full, achieves a mean per-image PSNR of 25.408±0.205 dB and RGB SSIM of 0.9279±0.0031, where the spread is the sample standard deviation across three training seeds. Its mean PSNR gain over the plain backbone B0 is 2.670 dB. Channel attention shows a consistent conditional benefit, whereas gains from multi-scale processing and the equal-parameter sampling comparison vary across seeds. Removing spatial attention yields 25.638±0.171 dB, indicating that this module does not provide the expected consistent benefit. Full has a median forward latency of 3.579 ms on an RTX 3090 Ti with a 512×512 input in FP32. A prototype built with FastAPI, React, and SQLite supports trained-model inference, batch jobs, and image comparison. Its browser outputs match corresponding CPU command-line results. The findings support an overall improvement under the current indoor synthetic-haze distribution and common training budget; generalization to real haze remains unverified.

Key words: image dehazing; multi-scale convolution; attention; ablation
