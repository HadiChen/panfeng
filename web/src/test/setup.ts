import "@testing-library/jest-dom";

// antd 6 的 Table/Drawer 等组件通过 responsiveObserver 读取 matchMedia，
// 测试环境没有可用实现，缺了会在渲染 Table 时直接抛 TypeError。
const matchMediaStub = (query: string) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener: () => undefined,
  removeListener: () => undefined,
  addEventListener: () => undefined,
  removeEventListener: () => undefined,
  dispatchEvent: () => false,
});
const globalScope = globalThis as unknown as Record<string, unknown>;
globalScope.matchMedia = matchMediaStub;
if (typeof window !== "undefined") {
  (window as unknown as Record<string, unknown>).matchMedia = matchMediaStub;
}

Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
  configurable: true,
  value: () => ({
    fillStyle: "",
    fillRect: () => undefined,
    clearRect: () => undefined,
    getImageData: () => ({ data: [] }),
    putImageData: () => undefined,
    createImageData: () => [],
    setTransform: () => undefined,
    drawImage: () => undefined,
  }),
});
