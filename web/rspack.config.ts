import path from "node:path";
import type { Configuration } from "@rspack/core";
import { rspack } from "@rspack/core";

const config: Configuration = {
  context: __dirname,
  entry: "./src/main.tsx",
  output: {
    path: path.resolve(__dirname, "dist"),
    clean: true,
    publicPath: "/",
    filename: "assets/[name].[contenthash:8].js",
  },
  resolve: { extensions: [".tsx", ".ts", ".jsx", ".js"] },
  module: {
    rules: [
      {
        test: /\.tsx?$/,
        exclude: /node_modules/,
        use: {
          loader: "builtin:swc-loader",
          options: {
            jsc: {
              parser: { syntax: "typescript", tsx: true },
              transform: { react: { runtime: "automatic" } },
            },
          },
        },
      },
      {
        test: /\.css$/,
        oneOf: [
          {
            include: /node_modules/,
            type: "css",
          },
          {
            use: ["postcss-loader"],
            type: "css",
          },
        ],
      },
    ],
  },
  // P3-3 / TODO:786, 799: 第三方依赖级分包。echarts（体量大且只有时序页用到，
  // 配合组件级动态 import 单独成块）、antd 与 react 全家桶各自成 vendor 块，
  // 主入口只保留业务代码与框架引导。
  optimization: {
    splitChunks: {
      chunks: "all",
      cacheGroups: {
        echarts: {
          test: /[\\/]node_modules[\\/]echarts[\\/]|zrender/,
          name: "vendor-echarts",
          priority: 30,
          reuseExistingChunk: true,
        },
        antd: {
          test: /[\\/]node_modules[\\/](antd|@ant-design|rc-motion|rc-picker|rc-table|rc-tree)[\\/]/,
          name: "vendor-antd",
          priority: 20,
          reuseExistingChunk: true,
        },
        reactVendor: {
          test: /[\\/]node_modules[\\/](react|react-dom|react-router|react-router-dom|@tanstack|scheduler)[\\/]/,
          name: "vendor-react",
          priority: 10,
          reuseExistingChunk: true,
        },
      },
    },
  },
  performance: {
    // P3-3 / TODO:799: 包体警告保持开启，优化前后产物大小记录在批次证据里。
    maxAssetSize: 300 * 1024,
    maxEntrypointSize: 500 * 1024,
  },
  plugins: [
    new rspack.HtmlRspackPlugin({ template: "./index.html" }),
    // favicon 等静态资源原样落到 dist 根，路径与 index.html 里的 /xxx 对齐。
    new rspack.CopyRspackPlugin({
      patterns: [{ from: path.resolve(__dirname, "public"), to: "." }],
    }),
  ],
  devServer: {
    host: "127.0.0.1",
    port: 5173,
    // BrowserRouter 直达路由（/decisions、/data-quality 等）回退到 index.html，
    // 否则刷新 / 直达路径会 404。
    historyApiFallback: true,
    proxy: [{ context: ["/api"], target: "http://127.0.0.1:8765" }],
  },
};

export default config;
