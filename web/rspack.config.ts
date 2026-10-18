import path from "node:path";
import { SemiRspackPlugin } from "@douyinfe/semi-rspack-plugin";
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
  // 配合组件级动态 import 单独成块）、semi-ui 与 react 全家桶各自成 vendor 块，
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
        semi: {
          test: /[\\/]node_modules[\\/]@douyinfe[\\/]/,
          name: "vendor-semi",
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
  plugins:
    process.env.NODE_ENV === "test"
      ? [new rspack.HtmlRspackPlugin({ template: "./index.html" })]
      : [
          new rspack.HtmlRspackPlugin({ template: "./index.html" }),
          new SemiRspackPlugin({
            // Semi's Rspack theme loader emits CSS from the imported component
            // styles, while the app already imports the compiled base CSS.
            // Keep the plugin's CSS rewrite disabled until its loader emits a
            // native Rspack CSS module instead of JavaScript source.
            omitCss: true,
          }),
        ],
  devServer: {
    host: "127.0.0.1",
    port: 5173,
    proxy: [{ context: ["/api"], target: "http://127.0.0.1:8765" }],
  },
};

export default config;
