DehazeLab Windows笔记本迁移包 使用顺序
2026-10-16

1. 把本迁移包整个文件夹保留在U盘，先阅读REPORT_zh-CN.md。
2. 在另一台电脑打开Codex，把TARGET_CODEX_PROMPT.txt全部内容作为消息发给它，并告诉它U盘上本文件夹的位置。
3. 若Codex可以读文件，也可直接要求它“读取本文件夹的REPORT_zh-CN.md和TARGET_CODEX_PROMPT.txt，按提示词接手并实际完成迁移验收”。
4. 先校验，后解包。PowerShell中可运行：
   powershell -NoProfile -ExecutionPolicy Bypass -File .\VerifyPackage.ps1
   或有Python时运行：python verify_package.py
   深度检查归档逐成员内容：python verify_package.py --deep
5. 项目原来在Ubuntu上运行，包含fcntl等Linux接口。推荐先检查已有WSL2；不要直接双击旧Linux环境来运行Windows程序。GPU可能3050或3060，必须实测，先CPU恢复网页即可。
6. 把01_project.tar.gz和02_runtime.tar解到新的本机Linux本地目录，例如WSL的~/DehazeLab_Transfer，得到project/与runtime/。不要覆盖已有同名项目。完整旧环境03_linux_environment.tar.gz仅在需要研究恢复时单独解，不当默认新环境。
7. U盘nas_backup保存所有原始数据与来源/历史包；交付文件文件夹可直接用Word/PowerPoint/PDF阅读器查看。项目有已构建frontend/dist和21套正式权重，无需重新训练或下载相同数据。
8. 新机按锁文件重建环境后，从project目录运行tools/prepare_portable_copy.py生成新路径CPU配置，再按提示词启动及核验。旧绝对路径和冻结文件不能全局替换。

当前剩余工作：真实雾图无参考验证、学校格式/导师评阅、正式查重与AIGC检测、签字、答辩与提交。不要将旧“全部完成”状态当作已经完成这些事情。

U盘里其他项目没有改动。原机源代码、环境、数据、权重与数据库仍保留。运输包有文件/逐成员SHA256清单；VERIFICATION_RECEIPT.json记录本次实际校验结果。目标机尚须实际验收，不能把这个回执当目标机已能运行。
