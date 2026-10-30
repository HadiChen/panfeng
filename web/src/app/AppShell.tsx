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
  { itemKey: "/", text: "研究总览", icon: <IconHome /> },
  { itemKey: "/decisions", text: "决策工作台", icon: <IconCheckList /> },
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
        <header className="panfeng-mark">
          <span>PF</span>
          <div>
            <strong>Panfeng</strong>
            <small>RESEARCH SYSTEM</small>
          </div>
        </header>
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
          <div className="header-title-block">
            <Typography.Title heading={5}>A 股研究终端</Typography.Title>
            <Typography.Text type="tertiary">
              FROZEN EVIDENCE / LOCAL ONLY
            </Typography.Text>
          </div>
          <div className="header-status">
            <span className="status-dot" />
            <span>LOCAL</span>
            <span className="header-divider" />
            <span>GET ONLY</span>
          </div>
        </Header>
        <Content className="panfeng-content">
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
