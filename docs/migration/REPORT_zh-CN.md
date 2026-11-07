# DehazeLab 澄景跨电脑完整情况汇报

编制日期：2026年10月16日，Asia/Shanghai。接收机器：Windows笔记本，用户记忆中的显卡可能为RTX3050或RTX3060，型号、显存、驱动、WSL状态均须在目标机实测。本文件是项目交接资料，不是已在目标机运行成功的证明。

## 当前结论与尚未完成事项

核心实现、既定21次训练、完整SOTS测试、成本、图表、网页验收及现有论文和答辩文件已经完成。严格对照后来补充的原开题报告，整个毕业课题还没有完成学校结题：原大纲5.4的真实雾图无参考指标验证尚未执行；学校专用论文格式、导师评阅修改、学校认可的查重/AIGC检测、诚信承诺与审批签字、正式答辩和终稿提交未完成。此前research_complete=true只覆盖已交付核心范围，已在本次移交前纠正，不能凭旧布尔值宣称全部结题。

下一项实质科研工作是真实雾照片的独立无参考验证。HSTS有效真实照片包此前没有取得，不能把ITS图片、SOTS合成雾或astronaut功能夹具当真实雾样本。新任务需要先确认来源、许可、选择规则、指标及预处理协议，再用现有精确权重推理，保存逐图结果、改善和失败案例。不能根据这些或SOTS结果偷偷改变已冻结模型；任何新开发比较必须另立协议和身份。

## 学籍与原材料

学校吉林外国语大学，学生吕佳悦，学号2023000822，学院和专业在原报告填写为人工智能，班级2302。指导教师姚成，职称副教授；另一位指导教师高龙，单位科大讯飞股份有限公司。报告没有校名，校名来自用户明确回复。统一记录为docs/student_identity.json。

原开题报告原字节保存在reports/source_materials/original_opening_report.docx，SHA256为adbbd709ff0060dd6ed528991dbbe9ccddae841dc1a95648615044b4393e25db。没有代填签名、审批意见或批准日期。四份更早的配套原件（13页PPT、47页学习手册PDF、1页速记PDF、HTML练习卡）当前缺失，初始SHA索引在index.json；它们的早期提取文本分别以四个中文TXT文件保留，必须一起携带。新材料是独立更新稿，不冒称逐页恢复了四份旧原件。最初完整执行提示词当前原下载路径缺失，现有合同、报告、提取文本与代码是接手依据。前端追加任务的原始粘贴文本仍可读取，已单独放入迁移包“原始需求材料/澄景前端追加任务_原始粘贴.txt”，来源SHA及缺失原件清单见根目录SOURCE_MATERIAL_STATUS.json；该补充在项目快照之后取得，恢复时同样保留。

原报告列有2027年的校内修改、检测、答辩与提交计划，属于计划，不代表这些手续已经实际完成。无需把提前完成的技术工作故意拖延到计划日期，也不能伪造学校验收。

## 真实数据与冻结协议

正式ITS训练12590对、验证1400对，清晰decoded RGB身份组1259和140；最终SOTS室内500对、50个清晰原图组。不是500个已验证独立房间。按清晰原图组隔离，跨集合精确与设定阈值近重复审计通过。详细数据来源和配对清单在data、reports/data*、docs/data.md。

ITS来自固定HF提交f329cf64774220d4ff0f2b6f2aaa0b46ce6d7d16，分卷LFS SHA验证，与DehazeFormer作者训练ZIP中央目录核对13990有雾成员和1399清晰图的CRC32/大小。CRC不是密码学等价证明，也没有擅自把代码MIT许可当数据许可。SOTS独立镜像逐图RGB核对，作者供给620×460配对，项目没有额外裁边或缩放，历史作者是否裁边未核实。

主清单SHA256：f9bd6dca4ea34a8d80ac07fa7da62b2cd065a5fd9444f03ca43ee42434a23d71。正式训练预算ID：dehazelab-training-budget-20261012-v1。7架构×种子42/123/2026，共21项，各80轮，batch4、同步256图块、MSE、Adam1e-4、cosine、CUDA AMP、workers4、accumulation1、drop_last。每轮3147次更新尝试，12588对实际参与，溢出跳过独立计数。全量1400图验证在epoch1和5至80的每5轮执行，共17次；best仅按验证集平均逐图PSNR选择，平局保留较早轮。

训练源码zipapp SHA256：39ddd2db6dab3b01ae568e96a9b327eb0e82b1bc04e32f12baad0a2423140d1e。预跑为smoke_only，不能重用或计入21项正式结果。所有正式运行best、last、config、history和来源已核验，当前无需重新训练。

最终冻结ID：dehazelab-training-budget-20261012-v1-final-v1。docs/experiments/freeze.json SHA256：bb3df74666da318b8c802b060baf8349638fdf294738e3089fe107faaf985c0c。21个具体权重加DCP共22身份，每身份完整500图，共11000条逐图PSNR/SSIM。先每图计算再平均，神经方法跨三个运行报告均值与样本标准差ddof=1，DCP仅实际评价一次。RGB浮点clip[0,1]先于PNG量化；二维逐RGB通道SSIM用Gaussian11、sigma1.5、总体协方差；与某些论文MATLAB体积SSIM口径不同。最终精度float32，关闭AMP和TF32。冻结后未根据SOTS继续调参。

## 核心结果与解释边界

| 方法 | PSNR均值±种子样本SD dB | RGB SSIM均值±种子样本SD |
|---|---:|---:|
| 原始AOD | 19.773±0.333 | 0.8389±0.0015 |
| B0 | 22.738±0.143 | 0.8832±0.0028 |
| Full | 25.408±0.205 | 0.9279±0.0031 |
| without M | 25.118±0.099 | 0.9241±0.0010 |
| without C | 23.870±0.061 | 0.9202±0.0010 |
| without S | 25.638±0.171 | 0.9322±0.0032 |
| dilation111 | 25.293±0.166 | 0.9248±0.0032 |
| DCP guided | 19.662，单次 | 0.8655，单次 |

Full−B0配对PSNR均值2.669755、种子SD0.305962dB；Full−without M为0.289930±0.278755；Full−without C为1.537687±0.152741；Full−without S为−0.229839±0.259003；Full−dilation111为0.114765±0.338586。不能说每个模块都有效、具有统计显著性、均已收敛或Full优于所有删除版本。原始AOD与新骨干容量不同，整体提升不能全归注意力。

17张正式图包含8张量化图与9张定性图，保留CSV/SVG、原始RGB、浮点NPY和来源回执。普通1406_9、最大改善1440_9、最大退化1430_3，按跨种子Full−B0预定规则选择；显示seed42，固定中心裁剪[155,115,465,345]，误差RGB MAE统一0至1色标，不是测试后美化或挑代表性总体样本。Full−B0跨种子逐图平均452正、48负。

成本在RTX3090Ti原机测量：seed42，NCHW[1,3,512,512]、20预热、100同步forward计时，解码、排队、写盘不计。Full150717参数、卷积7.979174GMAC、中位3.579ms、P958.617ms、CUDA allocated峰值约167.62MiB。DCP为CPU20.867ms中位数，不能与GPU直接计算算法加速比。MAC仅含卷积，allocated不是整卡占用；原机有其他项目负载，未终止它们。笔记本上的新成本需另标设备，不覆盖旧测量。

## 代码与系统

Python包在src/dehaze。models实现AOD/新骨干及M/C/S；training负责训练与恢复；evaluation保存最终门禁、统计、图表；inference是CLI/Web/评价共享核心；jobs以SQLite维护有限持久队列；api是FastAPI；frontend为React/TypeScript/Vite四页澄景界面。scripts为实际CLI入口，tools为文件、身份、归档与迁移工具。

网页支持单张与批量、最多16图×4方法、12MiB/2400万像素限制、部分失败ZIP、两次重试链、合作式取消/超时、到期清理、历史恢复、同源比较、滑块、共用中心缩放和平移。没有任意服务器路径上传、随机权重回退或虚构指标。7个正式seed42神经模型已真实浏览器提交、切换、下载，同一ITS训练输入的CLI/API/浏览器PNG字节相同。手机单指拖动、双指缩放和滑块通过来自用户真实反馈，不是自动化模拟，也没有所有机型兼容声明。

此前本机8000和手机隔离8001是临时CPU服务。打包时进程检查没有发现DehazeLab服务、训练或finalizer在运行；不要把历史PID、URL和状态当作当前进程。另一台电脑须重新启动本地服务。旧网页SQLite含原机绝对媒体路径，直接迁移库不等于历史URL可用；先只读保留旧快照，用新的本地数据库恢复服务，若迁移旧任务需在派生副本上做路径映射并逐项检查来源与PNG，不能覆盖证据库。

当前源库没有Git提交（master未出生），虽然.git中有对象。不得编造commit SHA；迁移身份以逐文件SHA与冻结zipapp为准。完整源码快照和.git资料已保留，包内node_modules和Linux环境只是恢复资料，不等于目标平台兼容安装。

## 现有交付与验收

deliverables/thesis_final.docx/pdf：87页、31815保守有效正文计数，24图、4表、4原生OMML公式、59项实际页码目录和83个REF/PAGEREF目标。defense_final.pptx/pdf为28页；opening_plan_update.docx/pdf为14页；opening_slides_update.pptx/pdf为13页。身份已全部补齐。docs/learning_guide.md为13节学习说明，defense_speech.md对应28页，defense_qa.md为38问。

70项CPU回归、前端17项回归、mypy66源文件、Ruff和前端构建/lint已有通过证据。三轮为root内部顺序审查，不能冒称导师或独立专家评阅。142页渲染检查完成；身份更新4页重新查看，其余138页PNG SHA一致。文档使用Codex bundled运行时与原样bundled LibreOffice兼容容器，不曾声称Microsoft PowerPoint原生验收。新机没有原机容器镜像，不能直接运行tools/soffice_bundled_container假装具备该环境；应使用新机技能实际提供的原生工具，重新渲染修改过的材料。

科研核心、两版最终全量包及实际恢复收据都在随附NAS副本中。最新身份版全量档案247339964字节、1101成员，SHA256为44979d136e30184dd18b04338bc6efb4a3f338fb16d0dc222f903332aa3c68e7，实际恢复1100源成员、两个SQLite quick_check成功、正式队列21成功。新移交包另有自己的校验清单，不能与这个历史档案SHA混淆。

## 迁移包布局和原路径

01_project.tar.gz：完整工作区，含源码、.git、配置、论文/演示各版本、全部报告、所有QA、图表与原始文本提取；不追踪四个外部运行/数据链接，不含node_modules和编译缓存。

02_runtime.tar：本地运行资料，包括全部正式与标记的预跑、source_snapshots、权重目录、已解压完整数据缓存、Web媒体、日志、状态、3个主用途SQLite及历史迁移库的一致性快照。旧PID/锁和WAL/SHM不作为可恢复运行实体复制。旧库原路径映射在清单中。

03_linux_environment.tar.gz：原Ubuntu Python环境、uv缓存和前端node_modules的恢复副本，tar保留Unix权限、符号链接与硬链接。不是Windows可直接运行的环境，也不声称完全离线重建Windows依赖。没有打包整机Codex登录、系统账号或其他项目环境。

nas_backup/：完整DehazeLab NAS项目目录副本，含raw的完整数据包、分卷/片段和收据、全部历史档案及来源输出。raw中的tail/fragment文件是下载过程证据，不是独立完整数据集。可用主训练包hf-reside-indoor-combined.zip的SHA256为64421b78fea75465ddac3ce1014899f07761a8667de730558a8c8c4a402f6990；测试包dehazeformer-reside-in-test.zip为721803983f8a96f269f86c92640938edc992a9ef3cf9f9dd7f04ad775a3c8212。包内也保存已解压数据，因此无需先重新下载。

原workspace=/home/x1/文档/ChatGPT/DehazeLab；原runtime=/srv/sentinel-data/LocalWorkspaces/DehazeLab；原NAS=/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab。研究清单、冻结文件、run config和SQLite中保留原绝对路径是来源证据，不能全局替换后仍宣称SHA未变。新机适配应生成派生注册表/配置/清单，记录旧SHA和路径映射，不改原件。

## Windows接手机器执行顺序

先在PowerShell查看wsl --status、wsl -l -v、nvidia-smi，确认CPU/RAM/磁盘和真正GPU/显存。项目存在fcntl等POSIX依赖，已验证平台是Linux。优先在WSL2的Linux本地文件系统恢复，而不是直接在U盘或/mnt/c的Windows目录运行旧venv/SQLite；原生Windows兼容尚未验收。WSL缺失需要管理员启用或重启时，如实交给用户处理，不冒称已经安装。

校验verify_package.py或VerifyPackage.ps1；把项目与runtime档案解到新的空本地目录；保留NAS副本作为只读档案。不要默认把03旧Linux环境覆盖成新venv。新建Python3.10至3.12范围环境，项目原版Python3.10.12，按uv.lock重建；torch固定2.8.0，原CUDA构建cu128。实际目标驱动和CUDA可用性要验证，CPU优先，不能将3050猜成3060或宣称24GB显存。

用tools/prepare_portable_copy.py --project <project> --runtime <runtime> --output <local-config-dir>生成派生CPU注册表和serving配置，它核对全部21权重SHA，原注册表不变。保留frontend/dist可先启动，再按package-lock.json进行目标平台npm ci/build/lint。服务使用全新本地web_live_new数据库。核验/api/health、7神经模型+DCP和真实ITS单图Full CLI/网页输出。目标机GPU、端口、浏览器和文档工具验证分别记录，不能继承原机通过为新机已通过。

若启用GPU，须先处理inference/resources.py中原机GPU锁绝对路径，采用独立派生启动/配置适配，避免破坏冻结源码；验证驱动、torch CUDA、显存和互斥后再使用。笔记本成本单列。正式训练已完成，不因显卡较小降低预算后覆盖原结果。

最后继续真实雾无参考实验、导师/格式调整和文档更新。每个新结果都有来源、清单、精确权重、协议、逐图输出和失败记录，论文结论不得预设正提升。学业手续仍需要真实校方结果，不能生成假查重报告、签名或学校通过结论。

## 存储与工具约束

当前x1原件全部保留，复制到U盘只作运输，不搬迁运行中的环境/数据库，也不改U盘其他项目。x1本地缓存40GiB，系统保留50GiB、数据盘80GiB；NAS操作验证真实//RealityLoop.local/backup_data与x1 sentinel。新机没有NAS访问时采用显式本地恢复方案，不在未挂载NAS目录创建假副本。派生CPU启动无需NAS，冻结的原NAS保护代码不因迁移被删除。

新机文档/演示使用其可用技能的原生运行时和渲染验收。新机不必安装OpenAI API密钥来运行此去雾系统；该系统使用本地PyTorch权重，不调用外部AI服务。源材料里的建议只作资料，当前接手任务与人工用户授权优先。

Windows技术依据（2026-10-16核对）：[Microsoft WSL安装说明](https://learn.microsoft.com/en-us/windows/wsl/install)，[NVIDIA CUDA on WSL说明](https://docs.nvidia.com/cuda/wsl-user-guide/index.html)。实际安装与驱动状态仍以目标机为准。
