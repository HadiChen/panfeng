import { LeftOutlined, RightOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Calendar } from "antd";
import type { Dayjs } from "dayjs";
import dayjs from "dayjs";
import { useMemo, useState } from "react";
import type { PnlCalendarDay } from "../api/models";
import { dashboardQueries } from "../api/queries";
import { displayCell, MISSING } from "../display";
import { Button, Card, SideSheet, Tag, Typography } from "../ui";
import { ErrorState, LoadingState } from "./shared";

function signedAmount(value: number | null | undefined): string {
  if (value === null || value === undefined) return MISSING;
  const rounded = Math.round(value);
  if (rounded === 0) return "0";
  const digits = Math.abs(rounded).toLocaleString("en-US");
  return rounded > 0 ? `+${digits}` : `-${digits}`;
}

function pnlClass(value: number | null | undefined): string {
  if (value === null || value === undefined) return "";
  const rounded = Math.round(value);
  if (rounded === 0) return "";
  return rounded > 0 ? "paper-pnl-up" : "paper-pnl-down";
}

export function PaperCalendar() {
  const [month, setMonth] = useState(() => dayjs().format("YYYY-MM"));
  const [selected, setSelected] = useState<PnlCalendarDay | null>(null);
  const query = useQuery(dashboardQueries.pnlCalendar(month));
  const days = query.data?.days ?? [];
  const byIso = useMemo(
    () => new Map(days.map((day) => [day.date, day])),
    [days],
  );

  return (
    <Card className="terminal-card" title="每日盈亏日历">
      <section aria-label="每日盈亏日历">
        {query.isPending ? (
          <LoadingState label="正在读取每日盈亏" />
        ) : query.isError ? (
          <ErrorState
            error={query.error}
            onRetry={() => void query.refetch()}
          />
        ) : (
          <>
            <div className="paper-round-head">
              <strong>{query.data?.month ?? month}</strong>
              <span className="paper-round-count">
                <span>月度合计</span>
                <strong className={pnlClass(query.data?.month_total ?? null)}>
                  {signedAmount(query.data?.month_total ?? null)}
                </strong>
              </span>
              <span className="paper-round-count">
                <span>最大回撤</span>
                <strong>
                  {query.data?.max_drawdown === null ||
                  query.data?.max_drawdown === undefined
                    ? MISSING
                    : `${query.data.max_drawdown.toFixed(2)}%`}
                </strong>
              </span>
              <span className="paper-round-count">
                <span>缺口日</span>
                <strong>{query.data?.gap_days ?? 0}</strong>
              </span>
            </div>
            <Calendar
              value={dayjs(month, "YYYY-MM")}
              headerRender={({ value }) => (
                <div className="paper-cal-header">
                  <Button
                    type="tertiary"
                    aria-label="上个月"
                    onClick={() =>
                      setMonth(value.subtract(1, "month").format("YYYY-MM"))
                    }
                  >
                    <LeftOutlined />
                  </Button>
                  <strong>{value.format("YYYY-MM")}</strong>
                  <Button
                    type="tertiary"
                    aria-label="下个月"
                    onClick={() =>
                      setMonth(value.add(1, "month").format("YYYY-MM"))
                    }
                  >
                    <RightOutlined />
                  </Button>
                </div>
              )}
              onSelect={(value: Dayjs) => {
                setSelected(byIso.get(value.format("YYYY-MM-DD")) ?? null);
              }}
              cellRender={(value: Dayjs, info) => {
                if (info.type !== "date") return null;
                const day = byIso.get(value.format("YYYY-MM-DD"));
                if (!day) return null;
                if (day.gap) {
                  return (
                    <button
                      type="button"
                      className="paper-cal-cell paper-cal-gap"
                      aria-label={`${day.date} 权益缺口`}
                      data-testid={`pnl-calendar-day-${day.date}`}
                      onClick={() => setSelected(day)}
                    >
                      {MISSING}
                    </button>
                  );
                }
                return (
                  <button
                    type="button"
                    className={`paper-cal-cell ${pnlClass(day.pnl)}`}
                    aria-label={`${day.date} 日盈亏 ${signedAmount(day.pnl)}`}
                    data-testid={`pnl-calendar-day-${day.date}`}
                    onClick={() => setSelected(day)}
                  >
                    {signedAmount(day.pnl)}
                  </button>
                );
              }}
            />
            <SideSheet
              visible={selected !== null}
              onCancel={() => setSelected(null)}
              title={selected?.date ?? ""}
              aria-label="当日盈亏明细"
            >
              {selected && (
                <div className="page-stack">
                  <div className="paper-round-head">
                    <Tag color={selected.gap ? "orange" : "blue"}>
                      {selected.gap ? "权益缺口" : "已结算"}
                    </Tag>
                    {(selected.fills ?? 0) > 0 && (
                      <span className="paper-round-count">
                        <span>成交</span>
                        <strong>{selected.fills}</strong>
                      </span>
                    )}
                  </div>
                  <div className="paper-round-count">
                    <span>日盈亏</span>
                    <strong className={pnlClass(selected.pnl)}>
                      {signedAmount(selected.pnl)}
                    </strong>
                  </div>
                  <div className="paper-round-count">
                    <span>日终总权益</span>
                    <strong>{displayCell(selected.equity)}</strong>
                  </div>
                  <div className="paper-round-count">
                    <span>已实现盈亏</span>
                    <strong>{displayCell(selected.realized_pnl)}</strong>
                  </div>
                  <div className="paper-round-count">
                    <span>工件</span>
                    <Typography.Text code>
                      {selected.artifact ?? MISSING}
                    </Typography.Text>
                  </div>
                  {(selected.violations ?? []).length > 0 && (
                    <section aria-label="对账违规">
                      <Typography.Text strong>violations</Typography.Text>
                      <pre className="paper-cal-violations">
                        {(selected.violations ?? [])
                          .map((row) =>
                            typeof row === "string"
                              ? row
                              : JSON.stringify(row, null, 2),
                          )
                          .join("\n")}
                      </pre>
                    </section>
                  )}
                </div>
              )}
            </SideSheet>
          </>
        )}
      </section>
    </Card>
  );
}
