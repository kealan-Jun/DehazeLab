import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";
const source = await readFile(
  new URL("../src/components/viewerMath.ts", import.meta.url),
  "utf8",
);
const code = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ES2022,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText;
const { fitScale, clampView, imageRect, panView, pointToImage, zoomAtPoint } =
  await import(
    `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`
  );
const image = { width: 640, height: 480 };
const pane = { width: 320, height: 240 };
const centered = { scale: 1, center: { x: 320, y: 240 } };

test("fit preserves aspect ratio and 100% means one CSS pixel per source pixel", () => {
  assert.equal(fitScale(image, pane, 0), 0.5);
  const rect = imageRect(centered, image, pane);
  assert.deepEqual(rect, { left: -160, top: -120, width: 640, height: 480 });
});
test("pointer-centered zoom preserves the same source pixel", () => {
  const pointer = { x: 200, y: 140 };
  const oldPixel = pointToImage(pointer, centered, pane);
  const zoomed = zoomAtPoint(centered, 2, pointer, image, pane);
  assert.deepEqual(pointToImage(pointer, zoomed, pane), oldPixel);
});
test("screen drag is converted to source coordinates; both panes share exactly one transform", () => {
  const view = panView(
    { ...centered, scale: 2 },
    { x: 40, y: 20 },
    image,
    pane,
  );
  assert.deepEqual(view.center, { x: 300, y: 230 });
  const leftRect = imageRect(view, image, pane),
    rightRect = imageRect(view, image, pane);
  assert.deepEqual(leftRect, rightRect);
  assert.deepEqual(pointToImage({ x: 160, y: 120 }, view, pane), view.center);
});
test("pan bounds prevent blank edges and tiny images remain centered", () => {
  assert.deepEqual(
    clampView({ scale: 1, center: { x: -500, y: 5000 } }, image, pane).center,
    { x: 160, y: 360 },
  );
  assert.deepEqual(
    clampView({ scale: 0.1, center: { x: -500, y: 5000 } }, image, pane).center,
    { x: 320, y: 240 },
  );
});
test("invalid scale is rejected instead of creating NaN geometry", () => {
  assert.throws(
    () => clampView({ scale: 0, center: { x: 0, y: 0 } }, image, pane),
    RangeError,
  );
});
