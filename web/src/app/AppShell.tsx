import {
  IconCalendar,
  IconCheckList,
  IconHistogram,
  IconHome,
  IconMenu,
  IconRefresh,
} from "@douyinfe/semi-icons";
import { Button, Layout, Nav, Typography } from "@douyinfe/semi-ui";
import { useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";

const navigation = [
  { itemKey: "/", text: "概览", icon: <IconHome /> },
  { itemKey: "/decisions", text: "v2 决策", icon: <IconCheckList /> },
  { itemKey: "/reports", text: "历史日报", icon: <IconCalendar /> },
  { itemKey: "/reviews", text: "复盘", icon: <IconRefresh /> },
  { itemKey: "/data-quality", text: "数据质量", icon: <IconHistogram /> },
];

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
  if (pathname === "/reviews" || pathname.startsWith("/reviews/")) {
    return "/reviews";
  }
  if (pathname.endsWith("/reviews")) {
    return "/reviews";
  }
  if (pathname === "/reports" || pathname.startsWith("/reports/")) {
    return "/reports";
  }
  return "/";
}

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { Header, Sider, Content } = Layout;

  return (
    <Layout className="panfeng-shell">
      <Sider
        className={
          mobileOpen
            ? "panfeng-sider is-open"
            : isCollapsed
              ? "panfeng-sider is-collapsed"
              : "panfeng-sider"
        }
      >
        <div className="panfeng-mark">
          <span>PF</span>
          <strong>Panfeng</strong>
        </div>
        <Nav
          isCollapsed={isCollapsed}
          selectedKeys={[getSelectedNavigationKey(location.pathname)]}
          items={navigation}
          onSelect={({ itemKey }) => {
            navigate(String(itemKey));
            setMobileOpen(false);
          }}
          onCollapseChange={(next) => setIsCollapsed(next)}
          footer={{ collapseButton: true }}
        />
      </Sider>
      <Layout>
        <Header className="panfeng-header">
          <Button
            type="tertiary"
            icon={<IconMenu />}
            aria-label="打开导航"
            onClick={() => {
              setIsCollapsed(false);
              setMobileOpen((open) => !open);
            }}
            className="mobile-nav-button"
          />
          <div>
            <Typography.Title heading={5}>本地研究台</Typography.Title>
            <Typography.Text type="tertiary">只读 · 本机模式</Typography.Text>
          </div>
        </Header>
        <Content className="panfeng-content">
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
