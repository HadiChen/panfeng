import {
  BarChartOutlined,
  CalendarOutlined,
  ExperimentOutlined,
  HomeOutlined,
  MenuFoldOutlined,
  MenuOutlined,
  MenuUnfoldOutlined,
  ReloadOutlined,
  UnorderedListOutlined,
} from "@ant-design/icons";
import { Button, Layout, Menu, Typography } from "antd";
import { useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { getSelectedNavigationKey } from "./navigation";

const navigation = [
  { itemKey: "/", text: "研究总览", icon: <HomeOutlined /> },
  {
    itemKey: "/decisions",
    text: "决策工作台",
    icon: <UnorderedListOutlined />,
  },
  { itemKey: "/reports", text: "历史日报", icon: <CalendarOutlined /> },
  { itemKey: "/reviews", text: "复盘", icon: <ReloadOutlined /> },
  { itemKey: "/research", text: "策略族研究", icon: <ExperimentOutlined /> },
  { itemKey: "/data-quality", text: "数据质量", icon: <BarChartOutlined /> },
];

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { Header, Sider, Content } = Layout;
  const selectedKey = getSelectedNavigationKey(location.pathname);

  const siderClass = mobileOpen
    ? "panfeng-sider is-open"
    : isCollapsed
      ? "panfeng-sider is-collapsed"
      : "panfeng-sider";

  return (
    <Layout className="panfeng-shell">
      <Sider
        className={siderClass}
        width={226}
        collapsed={isCollapsed}
        theme="dark"
      >
        <header className="panfeng-mark">
          <span>PF</span>
          <div>
            <strong>Panfeng</strong>
            <small>RESEARCH SYSTEM</small>
          </div>
        </header>
        <Menu
          theme="dark"
          mode="inline"
          inlineCollapsed={isCollapsed}
          selectedKeys={[selectedKey]}
          items={navigation.map(({ itemKey, text, icon }) => ({
            key: itemKey,
            icon,
            label: <span data-nav-label={text}>{text}</span>,
          }))}
          onClick={({ key }) => {
            navigate(key);
            setMobileOpen(false);
          }}
        />
        <div className="sider-collapse-footer">
          <Button
            type="text"
            aria-label={isCollapsed ? "展开侧边栏" : "收起侧边栏"}
            icon={isCollapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            onClick={() => setIsCollapsed((open) => !open)}
          />
        </div>
      </Sider>
      <Layout>
        <Header className="panfeng-header">
          <Button
            aria-label="打开导航"
            icon={<MenuOutlined />}
            onClick={() => {
              setIsCollapsed(false);
              setMobileOpen((open) => !open);
            }}
            className="mobile-nav-button"
          />
          <div className="header-title-block">
            <Typography.Title level={4} style={{ margin: 0 }}>
              A 股研究终端
            </Typography.Title>
            <Typography.Text type="secondary">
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
