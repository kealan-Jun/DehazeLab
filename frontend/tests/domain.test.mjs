import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';
const source = await readFile(new URL('../src/domain.ts',import.meta.url),'utf8');
const code = ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText;
const { jobSources, comparisonResults, batchStatus, trainingStatusLabel } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
const item = { id:'one',source_id:'same-source',filename:'same.png',model_id:'dcp_guided',status:'succeeded',width:640,height:480,input_url:'/api/input-one',output_url:'/api/output-one',cancel_requested:false };
test('duplicate names never combine different input identities',() => {
  const sources = jobSources({id:'batch-one',items:[item,{...item,id:'two',source_id:'other-source'}]});
  assert.equal(sources.length,2); assert.equal(sources[0].items.length,1); assert.notEqual(sources[0].id,sources[1].id);
});
test('comparison excludes cross-source, failed and spatially mismatched outputs',() => {
  const source = jobSources({id:'batch-one',items:[item,{...item,id:'two',width:320},{...item,id:'three',status:'failed'}]})[0];
  source.items.push({...item,id:'foreign',source_id:'other-source'});
  assert.deepEqual(comparisonResults(source).map(value => value.id),['one']);
});
test('same source id in another batch is isolated from an earlier result',() => {
  const current = jobSources({id:'new-batch',items:[item]})[0];
  const older = jobSources({id:'old-batch',items:[item]})[0];
  assert.notEqual(current.id,older.id);
});
test('cancel request, partial failure and expiry have distinct truthful display states',() => {
  const batch={status:'running',expired:false,partial_failure:false,items:[{...item,status:'running',cancel_requested:true}]};
  assert.equal(batchStatus(batch),'取消中');
  assert.equal(batchStatus({...batch,expired:true}),'结果已过期');
  assert.equal(batchStatus({...batch,status:'failed',partial_failure:true,items:[]}), '部分处理失败');
});
test('training state labels are Chinese while unrecognized real states remain visible',() => {
  for (const [value,label] of Object.entries({queued:'等待训练',running:'训练中',succeeded:'已完成',failed:'训练失败',cancelled:'已取消',interrupted:'已中断'})) {
    assert.equal(trainingStatusLabel(value),label);
  }
  assert.equal(trainingStatusLabel('future_backend_state'),'future_backend_state');
  assert.equal(trainingStatusLabel(undefined),'未记录');
});
