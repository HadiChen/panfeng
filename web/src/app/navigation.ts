// 路由 → 导航选中键的映射。独立成模块以便单测覆盖嵌套路由分支。
export function getSelectedNavigationKey(pathname: string) {
  if (pathname === "/") return "/";
  // `/decisions/:reportId/data-quality` is a data-quality page, not a decision page.
  if (
    pathname === "/data-quality" ||
    pathname.startsWith("/data-quality/") ||
    pathname.endsWith("/data-quality")
  ) {
    return "/data-quality";
  }
  if (pathname === "/decisions" || pathname.startsWith("/decisions/")) {
    return "/decisions";
  }
  if (pathname === "/pool" || pathname.startsWith("/pool/")) {
    return "/pool";
  }
  if (pathname === "/paper" || pathname.startsWith("/paper/")) {
    return "/paper";
  }
  if (pathname === "/reviews" || pathname.startsWith("/reviews/")) {
    return "/reviews";
  }
  if (pathname.endsWith("/reviews")) {
    return "/reviews";
  }
  if (pathname === "/reports" || pathname.startsWith("/reports/")) {
    return "/reports";
  }
  if (pathname === "/research" || pathname.startsWith("/research/")) {
    return "/research";
  }
  return "/";
}
