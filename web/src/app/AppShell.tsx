import {
  AppstoreOutlined,
  BarChartOutlined,
  ExperimentOutlined,
  HomeOutlined,
  MenuFoldOutlined,
  MenuOutlined,
  MenuUnfoldOutlined,
  UnorderedListOutlined,
  WalletOutlined,
} from "@ant-design/icons";
import { Button, Layout, Menu, Tooltip, Typography } from "antd";
import { useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { getSelectedNavigationKey } from "./navigation";

// 只展示当前在跑的决策/研究链路。历史归档页仍可由旧链接直达，但不占菜单入口，
// 避免用户把停产的归档数据误认为当日最新结论。
const navigation = [
  { itemKey: "/", text: "研究总览", icon: <HomeOutlined /> },
  {
    itemKey: "/decisions",
    text: "决策工作台",
    icon: <UnorderedListOutlined />,
  },
  { itemKey: "/pool", text: "候选池", icon: <AppstoreOutlined /> },
  { itemKey: "/paper", text: "模拟盘", icon: <WalletOutlined /> },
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
            <small>研究系统</small>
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
      <Layout className="panfeng-main">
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
            <span className="header-brand-title">A 股研究终端</span>
            <span className="header-divider" aria-hidden="true" />
            <Tooltip title="所有页面仅读取决策生成时的历史快照，只读展示、不会发单或改写数据">
              <Typography.Text type="secondary" className="header-subtitle">
                冻结证据 · 仅本地
              </Typography.Text>
            </Tooltip>
          </div>
          <div className="header-status">
            <span className="status-dot" />
            <span>本地 · UTC+8</span>
            <span className="header-divider" />
            <span>只读</span>
          </div>
        </Header>
        <Content className="panfeng-content">
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
