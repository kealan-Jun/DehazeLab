import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { Presentation, PresentationFile } from '@oai/artifact-tool';

// Run the copied module from the private build directory, where node_modules
// links to the desktop app's bundled runtime. No presentation package install.
const ROOT = process.env.DEHAZELAB_PROJECT_ROOT;
if (!ROOT || !path.isAbsolute(ROOT)) throw new Error('Set absolute DEHAZELAB_PROJECT_ROOT');
const buildDir = process.cwd();
const revision = process.argv[2] ?? 'v1';
if (!/^v\d+$/.test(revision)) throw new Error('Revision must be v<number>');
const skillBase='/home/x1/.codex/plugins/cache/openai-primary-runtime/presentations';
const skillVersion=(await fs.readdir(skillBase)).sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})).at(-1);
const SKILL=path.join(skillBase,skillVersion,'skills/presentations');
const PYTHON = '/home/x1/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3';
const { finalizePresentation, applyPresentationChartFont } = await import(pathToFileURL(path.join(SKILL, 'container_tools/artifact_tool_utils.mjs')).href);
const FONT = 'Noto Sans CJK SC';
const C = { ink:'#1D2428', muted:'#526065', accent:'#147D73', pale:'#EAF3F1', border:'#C9D3D3', white:'#FFFFFF' };
const presentation = Presentation.create({ slideSize:{width:1280,height:720} });
const data = JSON.parse(await fs.readFile(path.join(ROOT,'reports/data_validation.json'),'utf8'));
if (!data.formal_allowed || !data.final_test_allowed) throw new Error('Complete audited data required');
const probe = JSON.parse(await fs.readFile(path.join(ROOT,'reports/verification/model_smoke.json'),'utf8'));
const params = Object.fromEntries(probe.observations.map(x=>[x.architecture,x.parameters]));
const fontPolicy = {basis:'design',families:[FONT]};
const identity=JSON.parse(await fs.readFile(path.join(ROOT,'docs/student_identity.json'),'utf8'));
const advisors=identity.advisors.map(a=>a.name+'（'+(a.title??a.organization)+'）').join('、');

function text(slide, value, x,y,w,h,size=30,{bold=false,color=C.ink,align='left'}={}) {
  const s=slide.shapes.add({geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
  s.text=value;
  s.text.style={typeface:FONT,fontSize:size,bold,color,alignment:align,verticalAlignment:'top'};
  return s;
}
function slide(title,notes) {
  const s=presentation.slides.add(); s.background.fill=C.white;
  text(s,title,64,42,1152,74,44,{bold:true});
  text(s,'DehazeLab  正式实验答辩  2026-10-15',64,676,1040,28,18,{color:C.muted});
  text(s,String(presentation.slides.items.length).padStart(2,'0'),1150,676,64,28,18,{color:C.muted,align:'right'});
  s.speakerNotes.text=notes;
  return s;
}
function block(slide,label,x,y,w=220,h=72,size=26) {
  const s=slide.shapes.add({geometry:'rect',position:{left:x,top:y,width:w,height:h},fill:C.pale,line:{fill:C.accent,width:1.4}});
  s.text=label;s.text.style={typeface:FONT,fontSize:size,bold:false,color:C.ink,alignment:'center',verticalAlignment:'middle'};
  return s;
}
function link(slide,a,b,from='right',to='left',dashed=false) {
  return slide.shapes.connect(a,b,{kind:dashed?'straight':'elbow',fromSide:from,toSide:to,line:{fill:C.accent,width:2,style:dashed?'dashed':'solid'},tail:{type:'arrow',width:'med',length:'med'}});
}
function table(slide,values,x=64,y=164,w=1152,h=390,widths) {
  const t=slide.tables.add({rows:values.length,columns:values[0].length,left:x,top:y,width:w,height:h,values,columnWidths:widths});
  t.borders.assign({fill:C.border,width:1,style:'solid'});
  for(let r=0;r<values.length;r++) for(let c=0;c<values[0].length;c++) {
    const cell=t.getCell(r,c);cell.fill=r===0?C.pale:C.white;
    cell.text.style={typeface:FONT,fontSize:24,color:C.ink,bold:r===0,verticalAlignment:'middle'};
  }
  return t;
}
async function picture(slide,file,x,y,w,h,alt) {
  const bytes=await fs.readFile(file);
  slide.images.add({blob:bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),contentType:file.endsWith('.png')?'image/png':'image/jpeg',alt,fit:'contain',position:{left:x,top:y,width:w,height:h}});
}
const formal=JSON.parse(await fs.readFile(path.join(ROOT,'reports/experiment_summary.json'),'utf8'));
if(formal.research_state!=='verified_final_results'||formal.coverage.identities!==22) throw new Error('Verified complete results required');
const stats=formal.seed_statistics;
const results=formal.quality_and_cost;
const cases=JSON.parse(await fs.readFile(path.join(ROOT,'reports/figures/final',formal.freeze_id,'qualitative/selection.json'),'utf8'));
const source='正式证据：docs/experiments/freeze.json；reports/verification/final_results_audit.json；reports/evaluation/'+formal.freeze_id+'/statistics/seed_statistics.json；冻结SHA '+formal.freeze_sha256+'。';
const short={aod_original:'AOD',b0:'B0',full:'Full',without_m:'without M',without_c:'without C',without_s:'without S',dilation111:'d=1/1/1',dcp_guided:'DCP CPU'};
const pm=(o,d)=>o.std_ddof1===null?o.mean.toFixed(d):o.mean.toFixed(d)+' ± '+o.std_ddof1.toFixed(d);
const notesForCase=(role)=>{const c=cases.cases.find(c=>c.role===role);return source+' 固定规则：跨三个种子Full−B0的逐图PSNR差值排序，'+role+'。样本'+c.sample_id+'，平均差值'+c.selection_mean_seed_psnr_delta_db+'dB，显示seed42，中心裁剪[155,115,465,345]。图像为原始模型输出，没有额外增强。';};
async function casePicture(s,role,label,x,y,w,h){const c=cases.cases.find(c=>c.role===role);await picture(s,path.join(ROOT,'reports/figures/final',formal.freeze_id,'qualitative',c.rgb_files[label]),x,y,w,h,label);}


let s=slide('多尺度注意力图像去雾',source+' 开场说明研究内容、澄景系统与当前实验状态。身份依据用户提供的原开题报告，学校由用户另行确认。');
text(s,'K 估计网络与澄景模型评测系统',64,250,1100,84,48);
text(s,'21 次独立训练与完整 500 图测试\n模块贡献、失败案例与实际运行成本',64,408,1100,118,32,{color:C.muted});
text(s,`学校：${identity.school}  学院：${identity.college}  专业：${identity.major}\n姓名：${identity.name}  学号：${identity.student_id}  班级：${identity.class}\n指导教师：${advisors}`,64,550,1152,108,24,{color:C.muted});

s=slide('研究问题与评价目标',source+' 先说明模型质量、模块贡献与工程一致性分别需要不同证据，避免将系统可运行视为模型有效。');
text(s,'模型质量',64,175,330,58,34,{bold:true});
text(s,'在固定 RESIDE 室内协议下\n比较原始 AOD、新骨干与 DCP',440,175,770,100,32);
text(s,'模块贡献',64,315,330,58,34,{bold:true});
text(s,'独立训练 M、C、S 删除版本\n补充等参数 1/1/1 空洞率对照',440,315,770,100,32);
text(s,'系统一致性',64,455,330,58,34,{bold:true});
text(s,'网页、CLI 与最终评测共享推理\n对同一输入核对实际 PNG 像素',440,455,770,100,32);

s=slide('成对去雾输入与清晰参考',source+' 图像来自已审计 ITS 训练集 1000_10_0.74905.png 及其清晰参考1000.png。仅说明成对数据，不用于最终质量比较。');
await picture(s,'/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/hf_reside_indoor/reside-indoor/train/hazy/1000_10_0.74905.png',64,170,550,408,'ITS 有雾训练输入');
await picture(s,'/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/hf_reside_indoor/reside-indoor/train/gt/1000.png',666,170,550,408,'同一清晰原图');
text(s,'有雾图 I',64,595,550,50,28,{align:'center'});text(s,'清晰图 J',666,595,550,50,28,{align:'center'});

s=slide('大气散射与 K 恢复表达',source+' 参考AOD-Net ICCV2017原论文 doi:10.1109/ICCV.2017.511，以及作者prototxt。K是联合代数变量，并不是单独的透射率图。');
text(s,'I = J · t + A · (1 − t)',64,182,1152,88,46,{bold:true});
text(s,'Ĵ = K ⊙ I − K + 1',64,320,1152,88,46,{bold:true,color:C.accent});
text(s,'网络从 RGB 输入估计三通道 K\n输入 I 直接参与恢复，训练新模型输出不截断\n推理与质量评价统一截断至 [0, 1]',64,475,1120,148,30);

s=slide('暗通道与引导滤波基线',source+' He等CVPR2009暗通道 doi:10.1109/CVPR.2009.5206515，He等ECCV2010引导滤波 doi:10.1007/978-3-642-15549-9_1。本项目灰度引导滤波与原论文soft matting有差别。DCP固定参数来自src/dehaze/classical/dcp.py及冻结协议。');
const d1=block(s,'暗通道\n局部最小值',64,210,260,108),d2=block(s,'估计大气光 A\n与透射率 t',470,210,300,108),d3=block(s,'引导滤波\n恢复与截断',920,210,296,108);link(s,d1,d2);link(s,d2,d3);
text(s,'窗口 15，ω = 0.95，透射率下限 0.1\n大气光候选比例 0.001，引导半径 40，ε = 0.001',64,390,1120,116,32);
text(s,'亮物体、天空与非均匀光照可能破坏先验假设',64,555,1120,70,30,{color:C.muted});

s=slide('原始 AOD-Net 五层网络',source+' 作者源码commit 0f1d380955cce6cee44213ebef0bdb486cefff3e。原始网络全层3输出通道、步幅1；conv3输入cat(x1,x2)，conv4输入cat(x2,x3)，conv5输入cat(x1,x2,x3,x4)。恢复后保留作者最终ReLU。参数1,761。');
const a=[];for(let i=0;i<5;i++) a.push(block(s,`conv${i+1}\n${[1,3,5,7,3][i]} × ${[1,3,5,7,3][i]}\n输出 3 通道`,64+i*232,184,208,150));for(let i=0;i<4;i++)link(s,a[i],a[i+1]);
text(s,'conv3 输入：cat(x1, x2)        conv4 输入：cat(x2, x3)',64,393,1152,58,28);
text(s,'conv5 输入：cat(x1, x2, x3, x4)',64,466,1152,58,28);
text(s,'每层 ReLU，恢复后最终 ReLU，参数量 1,761',64,556,1152,58,30,{color:C.accent});

s=slide('新骨干与 M、C、S 连接',source+' 实现src/dehaze/models/backbone.py和attention.py。E2/E3第一层步幅2，精确跳跃尺寸双线性插值align_corners=False。新骨干150,717参数。虚线编码器跳跃；图示每个块为真实代码模块。');
const input=block(s,'I  3×H×W',64,148,232,64),e1=block(s,'E1  16×H×W',64,248,232,64),e2=block(s,'E2  32×H2×W2',64,348,232,64),e3=block(s,'E3  64×H4×W4',64,448,232,64);
const restore=block(s,'K⊙I−K+1',980,148,236,64),kh=block(s,'Softplus K',980,248,236,64),dd1=block(s,'D1  16×H×W',980,348,236,64),dd2=block(s,'D2  32×H2×W2',980,448,236,64);
const m=block(s,'M  d=1/2/4',64,556,232,64),c=block(s,'C  通道注意力',432,556,232,64),sp=block(s,'S  空间注意力',800,556,232,64);
link(s,input,e1,'bottom','top');link(s,e1,e2,'bottom','top');link(s,e2,e3,'bottom','top');link(s,e3,m,'bottom','top');link(s,m,c);link(s,c,sp);link(s,sp,dd2,'right','bottom');link(s,dd2,dd1,'top','bottom');link(s,dd1,kh,'top','bottom');link(s,kh,restore,'top','bottom');link(s,input,restore);link(s,e1,dd1,'right','left',true);link(s,e2,dd2,'right','left',true);
text(s,'H2 = ceil(H/2)\nH4 = ceil(H2/2)\nW 同理',435,445,360,102,24,{color:C.muted});

s=slide('多尺度模块 M',source+' 三条3×3空洞卷积分支各16通道、ReLU，rates1/2/4，cat48后1×1投影至64；等参数对照rates1/1/1。');
const mi=block(s,'E3 特征\n64 通道',64,296,220,100),b1=block(s,'3×3  d=1\n16 通道',440,170,230,88),b2=block(s,'3×3  d=2\n16 通道',440,300,230,88),b3=block(s,'3×3  d=4\n16 通道',440,430,230,88),mo=block(s,'cat 48 通道\n1×1 投影至 64',920,296,296,108);for(const b of [b1,b2,b3]){link(s,mi,b);link(s,b,mo);}
text(s,'1/1/1 对照保持相同参数量，检查感受野设置的作用',64,585,1152,60,28,{color:C.muted});

s=slide('通道注意力 C 与空间注意力 S',source+' 参考CBAM ECCV2018 doi:10.1007/978-3-030-01234-2_1。C采用空间avg/max共享MLP、reduction8，sigmoid逐通道乘；S采用通道avg/max拼接和7×7卷积sigmoid逐空间乘。');
text(s,'C：哪些通道更有用',64,178,550,56,36,{bold:true});
text(s,'空间平均池化与最大池化\n共享 MLP，压缩率 8\nsigmoid 权重逐通道乘特征',64,290,550,190,30);
text(s,'S：哪些位置更有用',666,178,550,56,36,{bold:true});
text(s,'通道平均池化与最大池化\n拼接后 7×7 卷积\nsigmoid 权重逐位置乘特征',666,290,550,190,30);
text(s,'注意力权重是可学习的特征调制，物理含义需单独验证',64,566,1152,70,28,{color:C.muted});

s=slide('独立训练的对照模型',source+' 参数量来自reports/verification/model_smoke.json实际模型。参数差异不是去雾质量结果。全部模型分别训练，without版本不是在Full已训练权重上直接切除。');
table(s,[['模型','区别','参数量'],['原始 AOD-Net','作者五层结构',String(params.aod_original)],['B0','新骨干，去除 M/C/S',String(params.b0)],['Full','新骨干 + M + C + S',String(params.full)],['without M','删除多尺度模块',String(params.without_m)],['without C','删除通道注意力',String(params.without_c)],['without S','删除空间注意力',String(params.without_s)],['dilation111','M 空洞率改为 1/1/1',String(params.dilation111)]],64,152,1152,480,[320,510,322]);

s=slide('完整审计后的数据规模',source+' 来源reports/data_validation.json、manifest SHA f9bd6dca4ea34a8d80ac07fa7da62b2cd065a5fd9444f03ca43ee42434a23d71。ITS12590训练1400验证；SOTS500测试。清晰原图1259/140/50，不能将500雾版本视为500独立场景。');
const chart=s.charts.add('bar',{position:{left:64,top:174,width:1152,height:365},categories:['ITS 训练','ITS 验证','SOTS 室内测试'],series:[{name:'有雾样本数',values:[12590,1400,500],fill:C.accent}],hasLegend:false,dataLabels:{showValue:true,position:'outEnd',numberFormatCode:'#,##0',textStyle:{fontSize:26,fill:C.ink,bold:true}},xAxis:{textStyle:{fontSize:26,fill:C.ink}},yAxis:{min:0,max:15000,majorUnit:5000,numberFormatCode:'#,##0',textStyle:{fontSize:24,fill:C.muted},majorGridlines:{fill:C.border,width:1,style:'solid'}}});applyPresentationChartFont(chart,{fontFamily:FONT});
text(s,'独立清晰原图数：1,259 / 140 / 50\n按清晰原图分组切分，房间身份未经核实',64,575,1152,80,28,{color:C.muted});

s=slide('数据来源与泄漏检查',source+' reports/data_author_mirror_crosscheck.json、data_validation.json。HF三分卷SHA与固定LFS提交一致，训练成员CRC/大小/文件名与作者finaltrain.zip中央目录对照；SOTS作者zip逐图RGB一致。CRC不是密码学证明，已在正文披露。');
table(s,[['检查','已得到的证据'],['来源','固定镜像提交、分卷 SHA、作者成员对照'],['配对与解码','训练 12,590，验证 1,400，测试 500'],['组间隔离','清晰原图身份交集 0'],['重复图检查','跨集合精确重复和设定阈值近重复均为 0']],64,164,1152,358,[330,822]);
text(s,'原始下载、审计记录与完整数据保留在验证后的 NAS',64,573,1152,65,28,{color:C.muted});

s=slide('冻结的共同训练预算',source+' docs/experiments/training_budget_freeze.json freeze dehazelab-training-budget-20261012-v1。7模型3种子21次；80轮batch4patch256Adam1e-4cosineAMPworkers4drop_lasttrue。每轮3147attempts，AMP skipped独立记录；验证1及5..80。');
table(s,[['项目','共同设定'],['架构与种子','7 个架构 × 42 / 123 / 2026，共 21 次'],['训练','80 轮，batch 4，同步 256×256 图块'],['优化','MSE，Adam 1e−4，cosine，CUDA AMP'],['验证与选权重','第 1 轮和每 5 轮，全图平均 PSNR 选 best'],['更新记账','每轮 3,147 次尝试，溢出跳过另计']],64,152,1152,442,[330,822]);
text(s,'80 轮表示相同资源预算，尚未证明所有模型已经收敛',64,616,1152,47,24,{color:C.muted});

s=slide('持久队列与断点恢复',source+' scripts/launch_formal_queue.py/run_experiments.py与checkpoint实现和恢复强制退出测试。源码冻结pyz与SHA保证后续文档UI编辑不改变正式训练。epoch边界last.pt恢复模型、Adam、cosine、AMP、RNG与DataLoader RNG；部分轮重跑。');
const q=block(s,'本地 SQLite\n串行 21 次',64,210,260,116),g=block(s,'项目 GPU 锁\n冻结源码执行',472,210,300,116),ck=block(s,'epoch 检查点\n完整状态恢复',950,210,266,116);link(s,q,g);link(s,g,ck);
text(s,'活动环境、锁、数据库与当前权重位于 SSD\n已完成输出和可恢复归档位于已验证 NAS\n未完成轮恢复时重跑，不合并不同训练身份',64,422,1152,170,32);

s=slide('最终指标与统计单位',source+' src/dehaze/metrics.py及finalization_protocol.md。先clip RGBfloat[0,1]、每图PSNR/SSIM后均值；skimage SSIM Gaussian11sigma1.5populationcov，默认5像素边界排除，与原MATLAB体积SSIM定义有差别。500图只有50清晰组，种子3次样本std。');
text(s,'PSNR = 10 log₁₀(1 / MSE)',64,176,1152,85,44,{bold:true});
text(s,'RGB 浮点 [0, 1]，先逐图计算，再求平均\nSSIM：Gaussian 11×11，σ = 1.5，总体协方差\n不把 PNG 量化结果代入浮点质量评价',64,300,1152,154,32);
text(s,'重复训练报告三个种子的均值、样本标准差和单次值\n分组配对比较使用 50 个清晰原图组',64,526,1152,106,30,{color:C.accent});

s=slide('完成的正式实验',source+' 7架构×3独立随机种子，80轮共同预算；全部训练成功后冻结，21权重+DCP各完整500图，共11000行。按验证选best，不根据最终测试调参。');
text(s,'21 / 21 次独立训练完成',64,184,1152,76,44,{bold:true,color:C.accent});
text(s,'22 / 22 个评价身份，各覆盖 500 幅图\n三个种子的均值、样本标准差与单次值均保留\n50 个清晰原图组，8 项固定设备成本实测',64,320,1152,178,34);
text(s,'best 根据验证集选择；冻结后没有测试驱动调参',64,575,1152,62,28,{color:C.muted});

s=slide('澄景去雾工作台',source+' 真实浏览器截图reports/screenshots/final_neural_full_1440x900_v2.jpg。ITS训练输入Full seed42结果，属于软件验收素材，不是最终模型比较图。');
await picture(s,path.join(ROOT,'reports/screenshots/final_neural_full_1440x900_v2.jpg'),240,150,800,500,'实际运行的澄景工作台');

s=slide('真实任务记录与失败处理',source+' src/dehaze/jobs/store.py/worker.py、reports/frontend_redesign_states.json、浏览器4项3success1failure与2次重试。取消running真实发生； expiry仅隔离实例注入到期时间由实际清理worker删除，明确功能QA范围。');
text(s,'持久任务',64,184,300,66,34,{bold:true});text(s,'排队、处理中、取消、失败和到期均来自实际记录',400,184,810,108,30);
text(s,'批量失败',64,332,300,66,34,{bold:true});text(s,'成功结果仍可下载 ZIP，失败项单独重试\n达到两次重试上限后收起重试入口',400,332,810,114,30);
text(s,'来源身份',64,497,300,66,34,{bold:true});text(s,'历史恢复使用 source_id，切图清除旧结果\n请求终止与尺寸校验防止过期结果混入',400,497,810,114,30);

s=slide('七个神经模型的网页验收',source+' 实际证据reports/verification/neural_web_runtime.json与neural_browser_downloads.json。真实浏览器上传ITS训练图，分4+3项提交，七模型全部成功；CLI/API/browser PNG字节相同，精确run_id和weight SHA匹配冻结seed42。不是SOTS质量评价。');
text(s,'七个正式神经权重均实际推理成功',64,180,1152,76,40,{bold:true});
text(s,'真实浏览器选图、提交、切换和下载\nCLI / API / 浏览器 PNG 逐字节相同\n输出保持 620 × 460，运行和权重身份一致',64,310,1152,184,34);
text(s,'CPU 服务验收与 GPU 最终质量测试分开记账',64,570,1152,70,30,{color:C.accent});

s=slide('桌面与移动端图像观察',source+' 实际CUA视口1440×900、1366×768、1920×1080、390×844、320×740均检查；mouse/keyboard共享坐标验证；用户手机补充实测拖动/双指缩放/滑块并明确反馈全部通过，证据phone_touch_user_acceptance.json；不是工具模拟。');
await picture(s,path.join(ROOT,'reports/screenshots/final_neural_full_390x844.jpg'),80,150,224,486,'390×844真实响应式工作台');
text(s,'适应窗口、100% 与放大观察\n原图和结果共享缩放及像素中心\n滑块支持方向键、Home、End\n窄屏处理面板可关闭并恢复焦点',420,184,786,226,32);
text(s,'神经模型结果已验收\n用户手机已实测拖动、双指缩放和滑块通过',420,499,786,98,30,{color:C.muted});

s=slide('完整 SOTS 室内测试结果',source+' 神经方法3独立训练种子，先每run500图均值，再mean±sampleSD ddof1；DCP一次，无种子误差。未做显著性推断。');
table(s,[['方法','PSNR / dB','RGB SSIM'],...results.map(r=>[short[r.architecture],pm(r.psnr,3),pm(r.ssim,4)])],64,155,1152,430,[320,416,416]);
text(s,'± 为 3 个训练种子的样本标准差；DCP 为单次评价',64,607,1152,52,26,{color:C.muted});

s=slide('三个种子的 PSNR',source+' 完整500图逐图均值，每个bar代表独立训练run，3次值全部展示，没有从最佳种子取代均值。');
const qaChart=s.charts.add('bar',{position:{left:64,top:170,width:1152,height:385},categories:formal.architectures.filter(r=>r.architecture!=='dcp_guided').map(r=>short[r.architecture]),series:[42,123,2026].map((seed,i)=>({name:'seed '+seed,values:formal.architectures.filter(r=>r.architecture!=='dcp_guided').map(r=>Number(stats.architectures[r.architecture].psnr.values_by_seed_order[i].toFixed(3))),fill:[C.accent,'#B07E16','#A74878'][i]})),hasLegend:true,legend:{position:'bottom',overlay:false,textStyle:{fontSize:24,fill:C.ink}},xAxis:{textStyle:{fontSize:24,fill:C.ink}},yAxis:{min:0,max:30,majorUnit:5,title:'PSNR / dB',textStyle:{fontSize:24,fill:C.muted},majorGridlines:{fill:C.border,width:1,style:'solid'}}});applyPresentationChartFont(qaChart,{fontFamily:FONT});
text(s,'Full：25.408 ± 0.205 dB；B0：22.738 ± 0.143 dB\nFull − B0：2.670 ± 0.306 dB，三个种子方向一致',64,584,1152,80,28);

s=slide('消融与等参数比较',source+' 配对Full−comparator，精确值来自同seed同sample_id，再每run均值和3seed样本SD。C条件贡献较稳定；M和dilation差值小且存在负种子；S没有稳定收益。');
const contrasts=['b0','without_m','without_c','without_s','dilation111'];
table(s,[['Full 减比较项','PSNR 差值 / dB','三个种子差值 / dB'],...contrasts.map(a=>{const r=stats.contrasts['full-minus-'+a].paired_per_image_delta.psnr;return [short[a],pm(r,3),r.values_by_seed_order.map(v=>v.toFixed(3)).join(' / ')];})],64,165,1152,348,[310,340,502]);
text(s,'without S 的质量均值最高，Full 并非全部比较中最优\nM 与等参数空洞率的小幅均值收益，尚无稳定优势证据',64,554,1152,102,30,{color:C.accent});

s=slide('最大改善案例',notesForCase('best'));
for(const [i,label] of ['Hazy','B0','Full','Reference'].entries()){await casePicture(s,'best',label,64+i*292,190,272,340);text(s,label,64+i*292,143,272,42,25,{align:'center'});}
text(s,'1440_9.png：三种子配对平均 +11.645 dB\n显示 seed42：B0 13.193 dB，Full 24.451 dB',64,568,1152,96,28);

s=slide('最大退化案例',notesForCase('worst')+' B0 seed42 PSNR24.1439 SSIM0.8722；Full22.0643/0.8566。不能因增强对比就断言恢复更准确。');
for(const [i,label] of ['Hazy','B0','Full','Reference'].entries()){await casePicture(s,'worst',label,64+i*292,190,272,340);text(s,label,64+i*292,143,272,42,25,{align:'center'});}
text(s,'1430_3.png：三种子配对平均 −2.384 dB\nFull 相比 B0，500 幅中有 48 幅的跨种子平均差为负',64,568,1152,96,28,{color:C.accent});

s=slide('质量与成本的取舍',source+' seed42，真实冻结权重，固定1×3×512×512，float32 AMP/TF32 off，20warm100sync；median不是平均值，DCP CPU另表。卷积MAC排除其他算子，CUDAallocated不是整卡。');
const costs=results.filter(r=>r.architecture!=='dcp_guided');
const costChart=s.charts.add('bar',{position:{left:64,top:165,width:1152,height:370},categories:costs.map(r=>short[r.architecture]),series:[{name:'GPU 前向中位数 / ms',values:costs.map(r=>Number(r.median_ms.toFixed(3))),fill:C.accent}],hasLegend:false,dataLabels:{showValue:true,position:'outEnd',numberFormatCode:'0.00',textStyle:{fontSize:24,fill:C.ink}},xAxis:{textStyle:{fontSize:24,fill:C.ink}},yAxis:{min:0,max:5,majorUnit:1,title:'中位延迟 / ms',textStyle:{fontSize:24,fill:C.muted},majorGridlines:{fill:C.border,width:1,style:'solid'}}});applyPresentationChartFont(costChart,{fontFamily:FONT});
text(s,'RTX 3090 Ti；单张 512×512，float32，AMP / TF32 关闭\n20 次预热，100 次同步计时；仅缓存模型前向',64,580,1152,84,28,{color:C.muted});

s=slide('固定条件下的成本记录',source+' benchmark精确身份和100重复点已校验。DCP运行CPU，不计算跨设备加速比；模型前向排除读图归一化PNG写盘与排队。');
table(s,[['方法','参数量','GMAC','中位 / P95 ms'],...results.map(r=>[short[r.architecture],String(r.parameters),r.macs===null?'不适用':(r.macs/1e9).toFixed(3),r.median_ms.toFixed(3)+' / '+r.p95_ms.toFixed(3)])],64,153,1152,425,[310,230,230,382]);
text(s,'神经网络在 GPU，DCP 在 CPU，不能作跨设备加速排名\nFull：分配峰值 167.62 MiB；网页端到端耗时另计',64,599,1152,70,26,{color:C.muted});

s=slide('结论与后续研究',source+' Full整体优于B0与原始AOD；不能将全部差值归于注意力，因为骨干和容量变化。S负结果保留，M与等参数比较有种子方向不一致。500图只有50clear groups，3seeds不足显著性，真实雾泛化未验证；用户手机触摸实测反馈通过。');
text(s,'当前数据与共同预算下，整体方案提高恢复质量\n通道注意力的条件性收益较稳定\n空间注意力没有稳定收益，保留负结果和失败图',64,176,1152,188,34,{bold:true});
text(s,'50 个原图组、3 个种子限制结论范围\n未根据最终测试调参；真实雾泛化需新的独立数据\n用户手机补充实测触摸操作通过',64,440,1152,172,30,{color:C.muted});

const pngDir=path.join(buildDir,`previews_${revision}`);await fs.mkdir(pngDir,{recursive:true});
for(const [i,item] of presentation.slides.items.entries()) {
  const png=await presentation.export({slide:item,format:'png',scale:1});
  await fs.writeFile(path.join(pngDir,`slide-${String(i+1).padStart(2,'0')}.png`),new Uint8Array(await png.arrayBuffer()));
}
const candidate=path.join(buildDir,`candidate_${revision}.pptx`);
await (await PresentationFile.exportPptx(presentation)).save(candidate);
const result=await finalizePresentation({workspaceDir:ROOT,candidatePath:candidate,finalPath:path.join(ROOT,`deliverables/defense_final_${revision}.pptx`),pythonExecutable:PYTHON,integrityValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_package_integrity.py'),layoutValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_layout_geometry.py'),layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--validate-heading-fit',...[10,12,13,21,23,27].flatMap(n=>['--require-native-table-slide',String(n)])],explicitTotalSlideCount:28,requiredNativeTableOwnerSlides:[10,12,13,21,23,27],requiredNativeChartOwnerSlides:[11,22,26],materializeLiteralChartWorkbooks:true,fontPolicy,verifyArtifactToolImport:true,receiptPath:path.join(buildDir,`defense_final_${revision}.validation.json`)});
console.log(JSON.stringify({slides:presentation.slides.items.length,revision,result}));
