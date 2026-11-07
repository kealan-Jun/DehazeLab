/** One source-pixel coordinate system shared by every comparison pane. */
export interface Point {
  x: number;
  y: number;
}
export interface Size {
  width: number;
  height: number;
}
export interface ImageView {
  scale: number;
  center: Point;
}

export function fitScale(image: Size, pane: Size, padding = 16): number {
  return Math.min(
    Math.max(1, pane.width - padding * 2) / image.width,
    Math.max(1, pane.height - padding * 2) / image.height,
  );
}

export function clampView(view: ImageView, image: Size, pane: Size): ImageView {
  if (
    !Number.isFinite(view.scale) ||
    view.scale <= 0 ||
    image.width <= 0 ||
    image.height <= 0
  )
    throw new RangeError(
      "Image dimensions and scale must be positive and finite",
    );
  const clampAxis = (
    center: number,
    extent: number,
    screen: number,
  ): number => {
    const visibleHalf = screen / (2 * view.scale);
    return visibleHalf >= extent / 2
      ? extent / 2
      : Math.min(extent - visibleHalf, Math.max(visibleHalf, center));
  };
  return {
    scale: view.scale,
    center: {
      x: clampAxis(view.center.x, image.width, pane.width),
      y: clampAxis(view.center.y, image.height, pane.height),
    },
  };
}

export function pointToImage(point: Point, view: ImageView, pane: Size): Point {
  return {
    x: view.center.x + (point.x - pane.width / 2) / view.scale,
    y: view.center.y + (point.y - pane.height / 2) / view.scale,
  };
}

export function zoomAtPoint(
  view: ImageView,
  nextScale: number,
  point: Point,
  image: Size,
  pane: Size,
): ImageView {
  const anchor = pointToImage(point, view, pane);
  return clampView(
    {
      scale: nextScale,
      center: {
        x: anchor.x - (point.x - pane.width / 2) / nextScale,
        y: anchor.y - (point.y - pane.height / 2) / nextScale,
      },
    },
    image,
    pane,
  );
}

export function panView(
  view: ImageView,
  delta: Point,
  image: Size,
  pane: Size,
): ImageView {
  return clampView(
    {
      ...view,
      center: {
        x: view.center.x - delta.x / view.scale,
        y: view.center.y - delta.y / view.scale,
      },
    },
    image,
    pane,
  );
}

export function imageRect(
  view: ImageView,
  image: Size,
  pane: Size,
): { left: number; top: number; width: number; height: number } {
  return {
    left: pane.width / 2 - view.center.x * view.scale,
    top: pane.height / 2 - view.center.y * view.scale,
    width: image.width * view.scale,
    height: image.height * view.scale,
  };
}
