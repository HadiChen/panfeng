import { CloseOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { DecisionStatusTag } from "../components/DecisionStatusTag";
import { EvidencePanel } from "../components/EvidencePanel";
import { SourceGateBadge } from "../components/SourceGateBadge";
import { SymbolCode } from "../components/SymbolCode";
import { isTimeLike } from "../display";
import {
  Banner,
  Button,
  Card,
  Descriptions,
  Empty,
  SideSheet,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
} from "../ui";
import {
  asRecord,
  asRecords,
  displayCell,
  EmptyState,
  ErrorState,
  fieldLabel,
  formatDateTime,
  isNotFound,
  LoadingState,
  labelOf,
  PageFrame,
  stringList,
  textValue,
  V1ArchiveNotice,
} from "./shared";

const candidateSideSheetTitleId = "candidate-side-sheet-title";

// 指标名优先按字段名翻译，未命中再按因子名/枚举翻译。
function indicatorLabel(key: string): string {
  const byField = fieldLabel(key);
  return byField === key ? labelOf(key) : byField;
}

function CandidateSideSheet({
  candidate,
  onClose,
}: {
  candidate: Record<string, unknown> | undefined;
  onClose: () => void;
}) {
  const code = textValue(candidate?.code, "未命名候选");
  const indicators = asRecord(candidate?.indicators);
  const sourceStatus = asRecord(candidate?.source_status);
  const entryBand = asRecord(candidate?.entry_band);
  const t1Plan = asRecord(candidate?.t1_plan);
  useEffect(() => {
    if (!candidate) return;
    // antd Drawer 会把 aria-labelledby 透传到 dialog 容器，无需再手动挂。
    return undefined;
  }, [candidate]);

  return (
    <SideSheet
      visible={Boolean(candidate)}
      onCancel={onClose}
      closable={false}
      title={<span id={candidateSideSheetTitleId}>{`候选详情：${code}`}</span>}
      footer={
        <Button
          type="tertiary"
          icon={<CloseOutlined aria-hidden="true" />}
          aria-label="关闭候选详情"
          onClick={onClose}
        >
          关闭
        </Button>
      }
    >
      {candidate ? (
        <section
          aria-label={`候选详情内容：${code}`}
          // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动证据区域可聚焦
          tabIndex={0}
          className="candidate-side-sheet-content"
        >
          <Space vertical align="start" spacing="medium" className="page-stack">
            <Descriptions
              row
              data={[
                { key: "名称", value: textValue(candidate.name) },
                { key: "分类", value: textValue(candidate.classification) },
                { key: "阶段", value: textValue(candidate.signal_stage) },
                {
                  key: "动作强度",
                  value: textValue(candidate.action_strength),
                },
                {
                  key: "入场区间",
                  value:
                    entryBand.low != null && entryBand.high != null
                      ? `${textValue(entryBand.low)} - ${textValue(entryBand.high)}`
                      : "-",
                },
                { key: "压力位", value: textValue(candidate.pressure) },
                { key: "失效位", value: textValue(candidate.invalidation) },
                { key: "禁止追高", value: textValue(candidate.no_chase) },
              ]}
            />

            <section aria-labelledby="candidate-indicators-title">
              <Typography.Title id="candidate-indicators-title" heading={5}>
                指标
              </Typography.Title>
              {Object.keys(indicators).length ? (
                <Descriptions
                  data={Object.entries(indicators).map(([key, value]) => ({
                    key: indicatorLabel(key),
                    value: textValue(value),
                  }))}
                />
              ) : (
                <Empty description="没有固化指标" />
              )}
            </section>

            <section aria-labelledby="candidate-gates-title">
              <Typography.Title id="candidate-gates-title" heading={5}>
                冻结数据源闸门
              </Typography.Title>
              {Object.entries(sourceStatus).map(([gateKey, rawGate]) => {
                const gate = asRecord(rawGate);
                return (
                  <div key={gateKey}>
                    <Space wrap>
                      <strong>{gateKey}</strong>
                      <SourceGateBadge
                        value={String(gate.status ?? "unknown")}
                      />
                      <span>{gate.allowed === true ? "允许" : "不允许"}</span>
                    </Space>
                    {gate.reason ? <p>{textValue(gate.reason)}</p> : null}
                    {asRecords(gate.observations).map((observation) => (
                      <Descriptions
                        key={`${gateKey}-${textValue(observation.source)}-${textValue(observation.status)}-${textValue(observation.data_date)}`}
                        data={Object.entries(observation).map(
                          ([key, value]) => ({
                            key: fieldLabel(key),
                            value: isTimeLike(value)
                              ? formatDateTime(value)
                              : textValue(value),
                          }),
                        )}
                      />
                    ))}
                  </div>
                );
              })}
            </section>

            <section aria-labelledby="candidate-t1-title">
              <Typography.Title id="candidate-t1-title" heading={5}>
                T+1 计划
              </Typography.Title>
              <Descriptions
                row
                data={[
                  {
                    key: fieldLabel("buy_day"),
                    value: textValue(t1Plan.buy_day),
                  },
                  {
                    key: fieldLabel("sell_earliest"),
                    value: textValue(t1Plan.sell_earliest),
                  },
                  { key: fieldLabel("note"), value: textValue(t1Plan.note) },
                ]}
              />
            </section>

            <section aria-labelledby="candidate-reasons-title">
              <Typography.Title id="candidate-reasons-title" heading={5}>
                理由码
              </Typography.Title>
              <Space wrap>
                {stringList(candidate.reason_codes).length ? (
                  stringList(candidate.reason_codes).map((reason) => (
                    <Tag key={reason}>{labelOf(reason)}</Tag>
                  ))
                ) : (
                  <Typography.Text type="tertiary">暂无理由码</Typography.Text>
                )}
              </Space>
            </section>
          </Space>
        </section>
      ) : null}
    </SideSheet>
  );
}

export function ReportDetailPage() {
  const { reportId = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [selectedCandidate, setSelectedCandidate] = useState<
    Record<string, unknown> | undefined
  >();
  const query = useQuery(dashboardQueries.report(reportId));
  const candidates = useMemo(
    () => asRecords(query.data?.opportunity_pool.candidates),
    [query.data?.opportunity_pool.candidates],
  );

  useEffect(() => {
    if (!location.hash.startsWith("#candidate-") || !candidates.length) return;
    const code = decodeURIComponent(location.hash.slice("#candidate-".length));
    const candidate = candidates.find(
      (item) => textValue(item.code, "") === code,
    );
    if (candidate) setSelectedCandidate(candidate);
  }, [location.hash, candidates]);

  if (query.isLoading) return <LoadingState label="正在读取日报" />;
  if (query.isError && isNotFound(query.error, "report_not_found"))
    return <EmptyState title="日报不存在" description="索引中没有这份日报。" />;
  if (query.isError)
    return (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    );
  const report = query.data;
  if (!report) return <EmptyState title="日报不存在" />;
  const hasConflict = Object.values(
    report.data_integrity.source_gates ?? {},
  ).some((gate) => gate.status === "conflict");

  const openCandidate = (candidate: Record<string, unknown>) => {
    const code = textValue(candidate.code, "");
    setSelectedCandidate(candidate);
    void navigate(
      {
        pathname: location.pathname,
        search: location.search,
        hash: `candidate-${encodeURIComponent(code)}`,
      },
      { replace: true },
    );
  };
  const closeCandidate = () => {
    setSelectedCandidate(undefined);
    void navigate(
      { pathname: location.pathname, search: location.search, hash: "" },
      { replace: true },
    );
  };

  return (
    <PageFrame
      title="日报详情"
      action={
        <Button type="tertiary" onClick={() => void query.refetch()}>
          重新读取
        </Button>
      }
    >
      <Space vertical align="start" spacing="medium" className="page-stack">
        <V1ArchiveNotice />
        <Card>
          <Space wrap>
            <Typography.Text strong>{report.report_id}</Typography.Text>
            <Tag>{report.trade_date}</Tag>
            <Tag>{labelOf(report.session)}</Tag>
            <DecisionStatusTag value={report.decision_status} />
            <Typography.Text type="tertiary">
              生成于 {formatDateTime(report.generated_at)}
            </Typography.Text>
          </Space>
        </Card>
        {hasConflict ? (
          <Banner
            type="warning"
            title="冲突证据"
            description="此处展示的是日报生成时冻结的冲突，不推断当前数据源状态。"
            closeIcon={null}
          />
        ) : null}

        <Tabs type="line" defaultActiveKey="candidates">
          <Tabs.TabPane tab="动作" itemKey="actions">
            {(report.final_actions ?? []).length ? (
              <Table
                rowKey={(row) => `${row?.rank ?? ""}-${row?.action_type ?? ""}`}
                pagination={false}
                dataSource={report.final_actions ?? []}
                columns={[
                  {
                    title: "顺序",
                    dataIndex: "rank",
                    render: (value: unknown) => displayCell(value),
                  },
                  {
                    title: "动作",
                    dataIndex: "action_type",
                    render: (value: unknown) => displayCell(value),
                  },
                  {
                    title: "标的",
                    dataIndex: "code",
                    render: (value: unknown) => (
                      <SymbolCode code={textValue(value, "")} />
                    ),
                  },
                  {
                    title: "可执行性",
                    dataIndex: "executable",
                    render: (value: boolean) => (
                      <Tag color={value ? "green" : "grey"}>
                        {value ? "可执行" : "不可执行"}
                      </Tag>
                    ),
                  },
                  {
                    title: "理由码",
                    dataIndex: "reason_codes",
                    render: (value: string[]) => (
                      <Space wrap>
                        {(value ?? []).map((reason) => (
                          <Tag key={reason}>{labelOf(reason)}</Tag>
                        ))}
                      </Space>
                    ),
                  },
                ]}
              />
            ) : (
              <Empty description="报告没有最终动作" />
            )}
          </Tabs.TabPane>

          <Tabs.TabPane tab="候选" itemKey="candidates">
            {candidates.length ? (
              <div
                className="table-scroll-region"
                // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动区域可聚焦
                tabIndex={0}
              >
                <Table
                  rowKey="code"
                  pagination={false}
                  dataSource={candidates}
                  columns={[
                    {
                      title: "标的",
                      dataIndex: "code",
                      render: (value: unknown) => (
                        <span id={`candidate-${textValue(value)}`}>
                          <SymbolCode code={textValue(value, "")} />
                        </span>
                      ),
                    },
                    {
                      title: "名称",
                      dataIndex: "name",
                      render: (value: unknown) => displayCell(value),
                    },
                    {
                      title: "分类",
                      dataIndex: "classification",
                      render: (value: unknown) => displayCell(value),
                    },
                    {
                      title: "理由码",
                      dataIndex: "reason_codes",
                      render: (value: unknown) => (
                        <Space wrap>
                          {stringList(value).map((reason) => (
                            <Tag key={reason}>{labelOf(reason)}</Tag>
                          ))}
                        </Space>
                      ),
                    },
                    {
                      title: "证据",
                      render: (
                        _value: unknown,
                        row?: Record<string, unknown>,
                      ) => {
                        if (!row) return null;
                        const code = textValue(row.code);
                        return (
                          <Button
                            type="tertiary"
                            aria-label={`查看候选 ${code}`}
                            onClick={() => openCandidate(row)}
                          >
                            查看
                          </Button>
                        );
                      },
                    },
                  ]}
                />
              </div>
            ) : (
              <Empty description="没有候选" />
            )}
          </Tabs.TabPane>

          <Tabs.TabPane tab="市场" itemKey="market">
            <pre>{JSON.stringify(report.market_state ?? {}, null, 2)}</pre>
          </Tabs.TabPane>
          <Tabs.TabPane tab="板块" itemKey="sectors">
            <pre>{JSON.stringify(report.sector_rotation ?? {}, null, 2)}</pre>
          </Tabs.TabPane>
          <Tabs.TabPane tab="数据证据" itemKey="evidence">
            <EvidencePanel
              gates={report.data_integrity.source_gates ?? {}}
              warnings={report.warnings ?? []}
            />
          </Tabs.TabPane>
          <Tabs.TabPane tab="输入工件" itemKey="inputs">
            <details>
              <summary>查看格式化输入 JSON</summary>
              <pre>{JSON.stringify(report.inputs ?? {}, null, 2)}</pre>
            </details>
          </Tabs.TabPane>
        </Tabs>

        <Space wrap>
          <Link
            to={`/reviews?report_id=${encodeURIComponent(report.report_id)}`}
          >
            查看复盘
          </Link>
          <Link
            to={`/data-quality?report_id=${encodeURIComponent(report.report_id)}`}
          >
            查看数据质量
          </Link>
        </Space>
      </Space>
      <CandidateSideSheet
        candidate={selectedCandidate}
        onClose={closeCandidate}
      />
    </PageFrame>
  );
}
