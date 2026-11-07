# 数据来源、准备和边界

项目主体协议为 ITS 按清晰原图分组训练/验证（种子 42，约 90%/10%），SOTS-Indoor 仅最终测试。没有房间/序列映射时，只能保证原图隔离，不能宣称室内房间完全隔离。测试集有雾样本数与独立清晰原图数分别统计。

## 当前实物与来源

2026-10-12 核对 [RESIDE 官方页](https://sites.google.com/view/reside-dehaze-datasets/reside-standard) 与 [作者下载清单](https://github.com/Boyiliee/RESIDE-dataset-link/blob/master/RESIDE-Standard.txt)。官网当前公布的 ITS/SOTS/HSTS 三个 bit.ly Dropbox 入口均实际返回 HTTP 404。百度网盘备用入口是 HTML 分享/提取界面，浏览器站点安全策略拒绝访问；没有绕过登录、验证码或安全策略。

研究作者 [DehazeFormer 仓库](https://github.com/IDKiro/DehazeFormer) 明确提供重排后的 RESIDE-IN，其中 train 是 ITS，test 是 SOTS indoor。其 [公开数据目录](https://drive.google.com/drive/folders/1ggEslNXkWT1GukuQZn0B-cKsBBOz5cfc) 中 test.zip 已真实下载并通过 ZIP CRC 校验；train.z01 与 train.z02 返回 Google Drive 下载配额限制，train.zip 最末分卷单独不能构成完整训练集。gUNet 仓库提供的两个后续 Drive 数据目录实际返回 404。

已取得 SOTS 作者镜像：500 个有雾图与 500 个同名清晰文件，实际为 50 张独立 RGB 清晰原图的 10 个雾版本；全部为 620×460，配对尺寸一致，无缺失、损坏、弱边缘对应候选。源压缩包 SHA-256 为 `721803983f8a96f269f86c92640938edc992a9ef3cf9f9dd7f04ad775a3c8212`。

作者只说明重排，未在 README 记录清晰图的具体裁边流程。该镜像已提供相同尺寸的配对图，本项目不再次裁边、缩放。论文应称“DehazeFormer 作者重排镜像协议”，不能声称已核实其与官方原压缩包逐字节一致。原始压缩包和收据保留，以便以后核对。代码仓库 MIT 许可不能自动解释为数据集许可；未找到压缩包独立许可文本，来源用途为作者公开研究评价数据。

另取得 [Hugging Face desonglll/reside-indoor](https://huggingface.co/datasets/desonglll/reside-indoor)，固定提交 `f329cf64774220d4ff0f2b6f2aaa0b46ce6d7d16`，三个分卷合计 4,737,488,407 字节，全部与公布 LFS SHA-256 一致。组合包为 4,737,505,699 字节，SHA-256 `64421b78fea75465ddac3ce1014899f07761a8667de730558a8c8c4a402f6990`，全部 ZIP 成员 CRC 通过并安全解压。

该镜像没有 README、上游来源台账和独立数据许可，因而进行了独立核查：DehazeFormer 作者可取得的训练归档中央目录，与镜像全部 13,990 个同名有雾图的 CRC32 和字节数一致；按当前文件名适配得到的每个清晰图，也与作者同名重复 GT 的 CRC32 和字节数一致。1,399 张独立清晰图不重复存储。CRC32 不是密码学证明，报告结合镜像发布 SHA-256、逐图审计和明确来源限制，将版本标为 `vetted_mirror_verified`；不声称与官方原包哈希等价。

HF 与作者 SOTS 镜像全部 500 张有雾图、50 张独立清晰图逐 RGB 像素一致，实际都为 620×460，未发现项目需要新增裁边的差异。文件 PNG CRC 不同不影响该像素事实。正式训练清单采用 HF ITS，最终测试清单采用作者 SOTS。实际训练 12,590 对/1,259 原图组，验证 1,400 对/140 原图组，测试 500 对/50 原图组；全部配对尺寸 620×460。缺失、损坏、对齐异常、弱边缘候选、精确有雾重复、跨集合组/清晰内容交集和近重复候选均为零，未删样本。

主清单 `data/manifests/manifest.jsonl` SHA-256 为 `f9bd6dca4ea34a8d80ac07fa7da62b2cd065a5fd9444f03ca43ee42434a23d71`，对应 `reports/data_validation.json` 的 verified_real、formal_allowed、final_test_allowed 均通过。详细证据见 reports/data_sources.json 与 reports/data_author_mirror_crosscheck.json。可选 HSTS 旧版官方入口的普通下载返回 HTML，未取得数据包，不影响核心数据就绪。

## 存储

原始压缩包位于 `/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab/raw`，每次读写通过实际 CIFS 源与 `.storage-volume.json` 核验。SSD 工作缓存位于 `/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache`，限制 40 GiB；系统和数据盘分别保留 50/80 GiB。解压前按压缩包声明的完整解压大小预检空间，路径穿越、软链接及特殊文件均拒绝。没有自动驱逐正在训练的数据。NAS 上不会运行 Python 环境、SQLite 或 GPU 训练。

## 下载与验收命令

```bash
.venv/bin/python scripts/download_data.py --google-drive-id 1yp6B54YoFrBDmgHwY45PX-tXrmldPDEV \
  --name dehazeformer-reside-in-test.zip --expected-bytes 406870167 --max-gib 1
.venv/bin/python scripts/prepare_data.py --spec data/source_spec.json \
  --output data/manifests --reports reports
```

普通公开 ZIP/TAR 使用 `--url`；已下载文件使用 `--archive`，解压目标通过 `--extract-to` 指定缓存内相对目录。支持含 ETag/Last-Modified 的 Range 续传；服务器身份、Content-Range 或文件长度异常时保留 `.part` 并拒绝错误续传。HTTP HTML/JSON/纯文本不能冒充压缩包。分卷必须完整组装和 CRC 检验后才解压。

配置 `subsets` 记录每个子集的 source_subset/source_version/hazy_dir/clear_dir。默认适配器按完整相同 stem 建立键映射；原始 RESIDE 带参数文件名需显式启用 `reside_parameters` 并核对当前实际文件，或提供 `mapping_csv`（列 hazy_path、clear_path，相对子目录路径）。不按排序 zip 配对。任何尺寸差异均暂留复核，不盲目硬编码裁边或任意拉伸。

主 JSONL 清单字段为 sample_id、source_subset、source_version、clean_id、group_id、hazy_path、clear_path、split、width、height，并保留文件 SHA-256、RGB 像素 SHA-256、配对边缘相关和 dHash。train/val/test 清单同次从主清单生成。精确训练/测试内容冲突仅移除训练侧并记原因，保留公开测试协议。64 位 dHash 汉明距离≤4 只生成近重复复核候选；不能代替穷尽的场景身份认证，不按模型成绩删除困难图。

`reports/data_validation.json` 的 verified_real 表示来源核验，formal_allowed 表示完整 ITS 与 SOTS 共同审计放行，final_test_allowed 表示完整 500 个 SOTS 配对审计放行。缺数据、来源不明、未处理异常时状态为 false。报告含清单校验值、逐集合样本/清晰原图/组数量、交集、缺失、异常和处理记录；不能通过编辑布尔字段制造数据完成。

## 读取与增强

`PairedDehazeDataset` 返回 `{'hazy': RGB CHW Tensor, 'clear': RGB CHW Tensor, 'sample_id': str}`，数值范围 0—1。训练使用 256×256 随机块和同步水平/垂直翻转；小图按相同 reflect 规则补齐。清晰图与有雾图共享位置与增强，不做独立颜色变换。验证/测试保持整图和原尺寸。训练驱动固定 Python/NumPy/PyTorch 与 worker 随机种子，数据集自身不随意重置随机状态。

合成测试夹具只用于测试同步增强、异常配对、分组隔离和安全解压；明确标为 synthetic_fixture，不作为研究样本或训练效果证据。SOTS 没有用于冒充 ITS 小样本训练。
