import path from "node:path";
import type { Configuration } from "@rspack/core";
import { rspack } from "@rspack/core";
import SemiPlugin from "@douyinfe/semi-webpack-plugin";

const config: Configuration = {
  context: __dirname,
  entry: "./src/main.tsx",
  output: {
    path: path.resolve(__dirname, "dist"),
    clean: true,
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
  plugins:
    process.env.NODE_ENV === "test"
      ? [new rspack.HtmlRspackPlugin({ template: "./index.html" })]
      : [
          new rspack.HtmlRspackPlugin({ template: "./index.html" }),
          new SemiPlugin({
            cssLayer: true,
          }),
        ],
  devServer: {
    host: "127.0.0.1",
    port: 5173,
    proxy: [{ context: ["/api"], target: "http://127.0.0.1:8765" }],
  },
};

export default config;
