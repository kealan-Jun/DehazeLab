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
  text(s,'DehazeLab  开题方案更新  2026-10-15',64,676,1040,28,18,{color:C.muted});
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
const source='本项目 docs/opening_plan_update.md、docs/references、docs/experiments/training_budget_freeze.json、data_validation.json；原开题报告已由用户提供用于身份核对，四份旧配套资料仍缺失；此为独立更新稿。';
let s=slide('图像去雾课题开题方案',source);
text(s,'基于多尺度注意力网络的\n图像去雾系统设计与实现',64,225,1152,150,44,{bold:true});
text(s,'执行方案更新稿，含完成后的追溯补充',64,435,1152,48,30,{color:C.muted});
text(s,`学校：${identity.school}  学院：${identity.college}  专业：${identity.major}\n姓名：${identity.name}  学号：${identity.student_id}  班级：${identity.class}\n指导教师：${advisors}`,64,505,1152,125,26,{color:C.muted});

s=slide('研究动机与课题范围',source+' 只在固定室内合成雾分布做有参考评价，真实照片无参考不计算PSNR/SSIM。');
text(s,'从单张有雾图恢复颜色、对比度和细节\n通过受控实验区分骨干和模块组合的作用\n把正式权重接入可操作、可追溯的澄景系统',64,185,1152,230,36);
text(s,'范围：室内图像恢复与本地系统，不扩展成视频或检测成果',64,555,1152,80,28,{color:C.muted});

s=slide('相关方法与研究定位',source+' AOD ICCV2017 doi:10.1109/ICCV.2017.511；DCP CVPR2009 doi:10.1109/CVPR.2009.5206515；guided ECCV2010 doi:10.1007/978-3-642-15549-9_1；CBAM ECCV2018 doi:10.1007/978-3-030-01234-2_1；RESIDE doi:10.1109/TIP.2018.2867951。');
text(s,'DCP 与引导滤波：传统物理先验对照\nAOD-Net：K 参数化恢复与作者五层基线\n编码器与解码器：跨尺度表征及跳跃连接\n通道 / 空间注意力：可独立控制的特征调制',64,183,1152,282,34);
text(s,'定位为已有机制的结构适配、受控比较与系统集成',64,566,1152,65,30,{color:C.accent});

s=slide('研究问题与对照关系',source);
text(s,'骨干变化：原始 AOD 与 B0\n模块组合：B0 与 Full\n条件贡献：Full 与 without M / C / S\n等参数控制：Full 与 dilation111',64,182,1152,274,36);
text(s,'研究完成不以所有模块都产生正收益为前提',64,562,1152,70,30,{color:C.accent});

s=slide('拟采用的网络技术路线',source+' 与实际定义一致；M rates1/2/4，C后S，Softplus K，输入直连恢复。图为可编辑native objects。');
const a=block(s,'RGB 输入 I',64,225,226,100),b=block(s,'编码器与解码器\n及跳跃连接',431,225,330,100),c=block(s,'Softplus K\nK⊙I−K+1',950,225,266,100);link(s,a,b);link(s,b,c);text(s,'瓶颈处依次加入 M → C → S\n保留独立模块开关与等参数空洞率对照\n输出尺寸和输入相同，训练及评价处理明确分开',64,418,1152,185,32);

s=slide('数据与分组设计',source+' 实际审计12590/1400/500，clear groups1259/140/50，无已核实房间标签。');
const ch=s.charts.add('bar',{position:{left:64,top:175,width:1152,height:350},categories:['ITS 训练','ITS 验证','SOTS 测试'],series:[{name:'有雾配对数',values:[12590,1400,500],fill:C.accent}],hasLegend:false,dataLabels:{showValue:true,position:'outEnd',textStyle:{fontSize:26,fill:C.ink}},xAxis:{textStyle:{fontSize:26,fill:C.ink}},yAxis:{min:0,max:15000,majorUnit:5000,textStyle:{fontSize:24,fill:C.muted}}});applyPresentationChartFont(ch,{fontFamily:FONT});text(s,'先按清晰原图分组，再同步裁剪和增强\nSOTS 保留最终测试，禁止按其成绩选权或调参',64,575,1152,90,28);

s=slide('模型与消融安排',source+' 七架构各独立训练3种子，不从Full权重删模块冒充消融。');
table(s,[['版本','目的','参数量'],['原始 AOD','保留作者结构','1761'],['B0','无新增模块的骨干','118691'],['Full','M + C + S','150717'],['without M','删除多尺度模块','119885'],['without C','删除通道注意力','149621'],['without S','删除空间注意力','150619'],['dilation111','等参数采样范围对照','150717']],64,158,1152,458,[300,560,292]);

s=slide('冻结的共同训练预算',source+' 预算在正式测试前固定，80轮为共同资源预算而非充分收敛证明。');
table(s,[['设定','协议'],['独立运行','7 架构 × 3 种子，共 21 次'],['训练输入','batch 4，同步 256×256 图块'],['优化','MSE，Adam 1e−4，cosine，80 轮'],['设备与精度','CUDA AMP；正式推理 float32'],['选权','全量 1400 验证图平均逐图 PSNR']],64,164,1152,415,[340,812]);

s=slide('评价设计与结论边界',source+' 固定RGB per-image mean PSNR与二维通道SSIM，Gaussian11sigma1.5；三种子样本标准差ddof1，不是CI。');
text(s,'每个权重完整覆盖同一 500 图清单\n逐图 PSNR / RGB SSIM 后平均\n3 个种子报告均值、样本标准差与单次值\n成本记录设备、尺寸、精度和真实计时范围',64,181,1152,270,34);
text(s,'50 个清晰原图组不等于 500 个独立场景',64,565,1152,66,30,{color:C.muted});

s=slide('澄景系统实现计划',source+' React/FastAPI/SQLite，代码环境live DB当前权重SSD，长期历史已验证NAS。');
const f=block(s,'React\n四个真实页面',64,218,270,110),api=block(s,'FastAPI / SQLite\n有限持久队列',470,218,340,110),inf=block(s,'共享推理核心\nCLI / 评价 / Web',964,218,252,110);link(s,f,api);link(s,api,inf);text(s,'真实权重可用性、来源身份、结果比较与下载\n部分失败、重试、取消、到期和恢复\n禁止随机权重演示，禁止显示虚构指标',64,424,1152,180,32);

s=slide('实施阶段与依赖',source+' 依赖表是执行顺序，不伪造校方截止日期；日期待填写。');
table(s,[['阶段','进入条件','交付证据'],['数据与实现','来源可核查','配对清单、结构与梯度检查'],['正式训练','共同预算冻结','21 个完整运行与检查点'],['最终评价','全部训练成功','22×500记录、统计与成本'],['系统与论文','真实结果冻结','神经网页、图表、最终材料']],64,175,1152,370,[290,400,462]);text(s,'学校截止时间待填写，按依赖推进，不虚构已批准时间表',64,592,1152,58,26,{color:C.muted});

s=slide('风险与控制措施',source+' 数据镜像证据强度、容量混杂、有限随机种子和恢复边界均在正文披露。');
text(s,'来源受限：保留镜像版本与作者交叉核对\n数据泄漏：按清晰原图分组并核查内容交集\n模块无收益：保留负结果及固定失败案例\n运行中断：本地 SQLite、GPU 锁、epoch 检查点',64,185,1152,267,33);
text(s,'长期产物仅写入实际 CIFS 与主机标识核验后的 NAS',64,567,1152,67,28,{color:C.muted});

s=slide('执行结果追溯补充',source+' 这是2026-10-15完成后追溯补充，不能改称为测试前已知的预期成绩。证据final_results_audit、neural_web_runtime、phone_touch_user_acceptance。');
text(s,'21 次训练与 22×500 最终测试已完成\nFull：25.408 ± 0.205 dB；B0：22.738 ± 0.143 dB\nwithout S：25.638 ± 0.171 dB，保留负消融结论',64,188,1152,218,33,{bold:true});
text(s,'七个神经方法通过网页 / CLI PNG 一致性验收\n用户手机补充验证拖动、双指缩放与滑块通过\n本页为事后执行补充，原研究问题和冻结协议不改写',64,478,1152,155,28,{color:C.muted});

const pngDir=path.join(buildDir,`previews_${revision}`);await fs.mkdir(pngDir,{recursive:true});
for(const [i,item] of presentation.slides.items.entries()){const png=await presentation.export({slide:item,format:'png',scale:1});await fs.writeFile(path.join(pngDir,`slide-${String(i+1).padStart(2,'0')}.png`),new Uint8Array(await png.arrayBuffer()));}
const candidate=path.join(buildDir,`opening_candidate_${revision}.pptx`);await(await PresentationFile.exportPptx(presentation)).save(candidate);
const result=await finalizePresentation({workspaceDir:ROOT,candidatePath:candidate,finalPath:path.join(ROOT,`deliverables/opening_update_${revision}.pptx`),pythonExecutable:PYTHON,integrityValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_package_integrity.py'),layoutValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_layout_geometry.py'),layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit',...[7,8,11].flatMap(n=>['--require-native-table-slide',String(n)])],explicitTotalSlideCount:13,requiredNativeTableOwnerSlides:[7,8,11],requiredNativeChartOwnerSlides:[6],materializeLiteralChartWorkbooks:true,fontPolicy,verifyArtifactToolImport:true,receiptPath:path.join(buildDir,`opening_update_${revision}.validation.json`)});console.log(JSON.stringify({slides:presentation.slides.items.length,result}));
