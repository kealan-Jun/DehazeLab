import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';
const source=await readFile(new URL('../src/api.ts',import.meta.url),'utf8');
const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText;
const {request}=await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
test('aborted obsolete polling remains an abort rather than a false offline error',async () => {
  const previous=globalThis.fetch;
  globalThis.fetch=async () => {throw new DOMException('superseded request','AbortError');};
  try { await assert.rejects(request('/api/jobs'),error=>error.name==='AbortError'); } finally {globalThis.fetch=previous;}
});
test('backend unavailable reason is retained as actionable error',async () => {
  const previous=globalThis.fetch;
  globalThis.fetch=async () => new Response(JSON.stringify({error:{code:'MODEL_UNAVAILABLE',message:'权重尚未就绪，请检查模型登记。'}}),{status:409});
  try {await assert.rejects(request('/api/models'),/权重尚未就绪/);} finally {globalThis.fetch=previous;}
});
