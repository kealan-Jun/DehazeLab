# DehazeLab 澄景课题交接

2026-10-16更新：完整毕业课题尚未结题，真实雾图无参考验证和学校审核提交流程仍缺；此前完成结论限定为核心研究实验、系统与现有交付文件。Windows迁移的最新全面报告与提示词在docs/migration。原机服务打包时没有运行。

正式实验、网页系统、最终材料、全量NAS归档和实际恢复均已完成核验。交接清单以 reports/final_delivery_manifest.json 为准，整体完成状态已写入 reports/completion_gate.json。

## 已完成研究

7个架构、种子42/123/2026各独立完成80轮，共21次。12590对ITS训练、1400对验证，SOTS室内500图仅用于冻结后的最终测试。21个精确best权重和DCP共22身份、11000条逐图记录，保留3种子波动、50清晰原图组的配对统计、完整训练/验证曲线，以及8项固定成本。验证集选best，没有测试后继续调参。冻结身份为dehazelab-training-budget-20261012-v1-final-v1。

Full为25.408±0.205 dB，RGB SSIM0.9279±0.0031。Full−B0配对PSNR为2.670±0.306 dB。without S为25.638±0.171 dB，空间注意力没有稳定收益；M与空洞率对照也有负种子。±表示3个独立种子的样本标准差，不是置信区间。500图只有50个清晰原图身份，不冒称500个独立房间。17张正式图含普通、最大改善、最大退化样例，各保留全图、中心裁剪和固定色标误差图。失败案例1430_3如实保留。

成本使用seed42、512×512、纯float32、关闭AMP/TF32、20预热和100同步forward计时。Full约3.579ms为GPU纯前向中位数，不等于网页响应时间。DCP为CPU单独测量，MAC仅含卷积，峰值为allocated；详情见正式benchmark。机器有其他项目GPU负载，未停止它们。

## 使用与文件

主网页：[澄景本机服务](http://127.0.0.1:8000/)。当前CPU服务有7个正式seed42神经模型及DCP，可上传、批量处理、比较、下载、查询历史和查看真实实验分析。七模型CLI/API/浏览器下载PNG逐字节一致。用户手机已实测单指拖动、双指缩放和滑块通过。独立手机入口本次为http://192.168.1.145:8001/，须同一局域网及该CPU服务仍运行；它使用独立QA数据库。

- deliverables/thesis_final.docx / thesis_final.pdf：87页，正文31815有效字，24图、4表、4原生公式，59项实际页码目录。
- deliverables/defense_final.pptx / defense_final.pdf：28页正式结果答辩，原生图表与表格可编辑。
- deliverables/opening_plan_update.docx / opening_plan_update.pdf：14页开题方案更新稿，保留原计划与日期并追加真实执行结果。
- deliverables/opening_slides_update.pptx / opening_slides_update.pdf：13页独立开题演示更新稿。
- docs/learning_guide.md：从公式、代码到复现的13节学习说明。
- docs/defense_speech.md：与28页逐页对应的讲稿，实际演讲时间请排练掌握。
- docs/defense_qa.md：38问，包含S负结果、失败案例、统计单位和成本口径。
- docs/user_manual.md、deployment.md、development.md、api.md：系统操作、部署、开发和接口说明。

学籍与导师信息已依据用户新提供的原开题报告及学校回复补齐：吉林外国语大学，吕佳悦，学号2023000822，学院/专业人工智能，2302班；指导教师姚成（副教授）、高龙（科大讯飞股份有限公司）。原13页PPT、47页PDF学习手册、1页速记PDF和HTML练习卡当前原路径缺失，初始SHA索引保留；新开题材料是独立更新文件，不能声称逐页复制了缺失原稿。学校专用模板和校方提交手续没有被假称完成。

## 复核与恢复

只读核验正式运行：`.venv/bin/python scripts/finalize_experiments.py --status`。只读检查图表源：`.venv/bin/python scripts/plot_experiments.py --status`。该命令的formal_figures_generated=false表示本次只读调用没有生成图；现有17张审定图和SHA在reports/verification/formal_figure_visual_review.json。无需重训或重复最终测试。

代码及配置在本工作区。环境、活跃SQLite、缓存、锁和当前权重在/srv/sentinel-data/LocalWorkspaces/DehazeLab。NAS项目根为/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab，读写必须先核验真实//RealityLoop.local/backup_data挂载及host sentinel。缓存40GiB，系统与数据盘预留50/80GiB。全量与科研核心档案含完成运行和可恢复权重；恢复先到新的本地空目录，不覆盖活动环境或库。

科研核心已归档并实际恢复，收据为reports/formal_experiments_completed_export_receipt.json及formal_experiments_restore_verification.json。最终全量包及实际恢复结果见reports/final_full_export_receipt.json、final_full_restore_verification.json。所有归档保留原源，不迁移当前推理权重或在SMB运行数据库。

三轮内部顺序审查记录、142页图像审查、目录/引用、70项CPU回归、前端17项回归及静态检查证据均进入reports和docs/reviews。完整证据入口为reports/evidence_index.csv。最终工具检查确认原dehazelab后续任务已不存在，无活动任务需要暂停，未新建或重复安排。

最终全量包247,339,964字节、1,101成员，SHA256为44979d136e30184dd18b04338bc6efb4a3f338fb16d0dc222f903332aa3c68e7。实际解包重验1,100源成员，两个SQLite quick_check通过；正式库仍21项成功。归档完成后的状态与回执作为独立closeout附录随档案保留。

2026-10-15身份更新：本次新提供的是原开题报告DOCX，与先前四份配套PPT/PDF/HTML不同，已保存为reports/source_materials/original_opening_report.docx。四套最终材料共8文件完成身份更新，4个变动页面重新查看，其余138页PNG与此前已验收页面SHA完全相同。正文31815有效字、59目录项、83交叉引用及冻结实验结果保持一致。身份更新验收：reports/verification/identity_update_acceptance.json；备份以最新final_full_export_receipt及恢复回执为准，旧档案保留不覆盖。

身份更新版本已纳入最新全量NAS档案并实际恢复，原开题报告、统一身份来源、四套新文件和审查回执均保留；旧身份占位版档案不覆盖。
