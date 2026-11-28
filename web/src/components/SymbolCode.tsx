import { useQuery } from "@tanstack/react-query";
import { useCallback } from "react";
import type { SymbolDirectoryResponse } from "../api/models";
import { dashboardQueries } from "../api/queries";

/**
 * 股票代码 → 名称的小展示层。
 *
 * 名称来自库里已经 ingest 的静态目录（全市场快照 / symbols / 行业成分表），
 * 一次取回、全页复用；查不到名称就只显示代码，不猜、不拼、不联网补抓。
 * 名称与代码分成两个节点渲染，代码仍是独立的 `<code>`，便于对照原始标识符。
 */

// react-query 会对同一份目录返回同一个对象引用，按引用缓存索引，避免每行都
// 做一次 5900 条目的线性查找。
const indexCache = new WeakMap<object, Map<string, string>>();

function indexOf(directory: SymbolDirectoryResponse): Map<string, string> {
  const cached = indexCache.get(directory);
  if (cached) return cached;
  const index = new Map<string, string>();
  for (const row of directory.items) index.set(row.thscode, row.name);
  indexCache.set(directory, index);
  return index;
}

/** 单个代码的名称；目录未就绪或未收录时返回 null。 */
export function useSymbolName(thscode: string): string | null {
  const { data } = useQuery(dashboardQueries.symbolDirectory());
  if (!data) return null;
  return indexOf(data).get(thscode) ?? null;
}

/**
 * 批量查名：返回 `code → name` 的查询函数，给「循环里要名称」的场景用
 * （循环内不能调 hook）。目录未就绪时一律返回 null。
 */
export function useSymbolNames(): (thscode: string) => string | null {
  const { data } = useQuery(dashboardQueries.symbolDirectory());
  return useCallback(
    (thscode: string) => (data ? (indexOf(data).get(thscode) ?? null) : null),
    [data],
  );
}

export function SymbolName({
  code,
  name,
  className,
}: {
  code: string;
  name?: string | null;
  className?: string;
}) {
  const classes = className ? `symbol-cell ${className}` : "symbol-cell";
  if (!name) return <code className={classes}>{code}</code>;
  return (
    <span className={classes}>
      <span className="symbol-cell-name">{name}</span>
      <code className="symbol-cell-code">{code}</code>
    </span>
  );
}

/** 自带目录查询的便捷版本：表格里直接 `<SymbolCode code={code} />`。 */
export function SymbolCode({
  code,
  className,
}: {
  code: string;
  className?: string;
}) {
  return (
    <SymbolName code={code} name={useSymbolName(code)} className={className} />
  );
}
