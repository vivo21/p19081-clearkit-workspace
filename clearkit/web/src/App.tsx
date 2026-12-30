import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  api,
  formatMoney,
  formatRate,
  STATUS_LABELS,
  yuanToCents,
  type Batch,
  type Declaration,
  type HsCode,
  type Region,
  type Status,
} from "./api";

const STATUS_OPTIONS: Status[] = ["submitted", "inspecting", "released", "rejected", "returned"];

function formatUtc(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    timeZone: "UTC",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }) + " UTC";
}

function StatusBadge({ status }: { status: Status }) {
  return <span className={`status status-${status}`}>{STATUS_LABELS[status]}</span>;
}

export default function App() {
  const today = new Date().toISOString().slice(0, 10);
  const [regions, setRegions] = useState<Region[]>([]);
  const [hsCodes, setHsCodes] = useState<HsCode[]>([]);
  const [declarations, setDeclarations] = useState<Declaration[]>([]);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState<Declaration | null>(null);
  const [notice, setNotice] = useState<Batch | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  const [regionFilter, setRegionFilter] = useState("");
  const [form, setForm] = useState({
    submissionNo: "",
    orderNo: "",
    regionCode: "",
    hsCode: "",
    amountYuan: "12000.00",
    businessDate: today,
    draft: false,
  });

  const regionNames = useMemo(
    () => Object.fromEntries(regions.map((item) => [item.code, item.name])),
    [regions],
  );
  const hsMap = useMemo(
    () => Object.fromEntries(hsCodes.map((item) => [item.code, item])),
    [hsCodes],
  );

  async function fetchList(statusValue = statusFilter, regionValue = regionFilter) {
    try {
      const data = await api.declarations({
        status: statusValue || undefined,
        region: regionValue || undefined,
        limit: 50,
      });
      setDeclarations(data.items);
      setTotal(data.total);
      setLoadError(null);
      if (selected) {
        const updated = data.items.find((item) => item.declaration_no === selected.declaration_no);
        if (updated) setSelected(updated);
      }
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : "列表读取失败");
    }
  }

  useEffect(() => {
    let alive = true;
    Promise.all([api.regions(), api.hsCodes()])
      .then(([regionData, hsData]) => {
        if (!alive) return;
        setRegions(regionData.items);
        setHsCodes(hsData.items);
        setForm((current) => ({
          ...current,
          regionCode: current.regionCode || regionData.items[0]?.code || "",
          hsCode: current.hsCode || hsData.items[0]?.code || "",
        }));
        setLoadError(null);
      })
      .catch((error: unknown) => {
        if (alive) setLoadError(error instanceof Error ? error.message : "基础数据读取失败");
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api
      .declarations({
        status: statusFilter || undefined,
        region: regionFilter || undefined,
        limit: 50,
      })
      .then((data) => {
        if (!alive) return;
        setDeclarations(data.items);
        setTotal(data.total);
        setLoadError(null);
      })
      .catch((error: unknown) => {
        if (alive) setLoadError(error instanceof Error ? error.message : "列表读取失败");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [statusFilter, regionFilter]);

  async function submitDeclaration(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setToast(null);
    setNotice(null);
    if (!form.submissionNo.trim() || !form.orderNo.trim()) {
      setFormError("请填写申报号与订单号");
      return;
    }
    try {
      const declaredValueCents = yuanToCents(form.amountYuan);
      setSubmitting(true);
      const result = await api.create({
        submission_no: form.submissionNo.trim(),
        order_no: form.orderNo.trim(),
        destination_region_code: form.regionCode,
        hs_code: form.hsCode,
        declared_value_cents: declaredValueCents,
        business_date: form.businessDate || undefined,
        submit: !form.draft,
      });
      setNotice(result);
      setSelected(result.declarations[0] ?? null);
      await fetchList();
    } catch (error) {
      setFormError(error instanceof Error ? error.message : "提交失败，请稍后重试");
    } finally {
      setSubmitting(false);
    }
  }

  async function submitDraft() {
    if (!selected || selected.status !== "draft") return;
    setFormError(null);
    setToast(null);
    try {
      const updated = await api.submit(selected.declaration_no);
      setSelected(updated);
      setToast("草稿已提交，已取得受理号");
      await fetchList();
    } catch (error) {
      setFormError(error instanceof Error ? error.message : "提交草稿失败");
    }
  }

  const selectedHs = selected ? hsMap[selected.hs_code] : undefined;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-block">
          <div className="brand-mark">CK</div>
          <div>
            <h1>ClearKit 清关申报联调台</h1>
            <p>跨境申报 · 回执验签 · 补资料重提 · 税费对账</p>
          </div>
        </div>
        <div className="top-stats" aria-label="数据概览">
          <div className="stat-chip">
            <span>关区</span>
            <strong>{regions.length}</strong>
          </div>
          <div className="stat-chip">
            <span>商品编码</span>
            <strong>{hsCodes.length}</strong>
          </div>
          <div className="stat-chip">
            <span>筛选结果</span>
            <strong>{total}</strong>
          </div>
          <div className="seed-chip">种子 20261227 · 本地沙箱</div>
        </div>
      </header>

      <main className="workspace">
        <section className="card create-card" aria-label="新建申报">
          <div className="card-heading">
            <div>
              <span className="eyebrow">申报入口</span>
              <h2>新建清关申报</h2>
            </div>
            <span className="hint">超值自动拆单</span>
          </div>

          <form onSubmit={submitDeclaration} className="declaration-form">
            <label htmlFor="submission-no">申报号</label>
            <input
              id="submission-no"
              value={form.submissionNo}
              onChange={(event) => setForm({ ...form, submissionNo: event.target.value })}
              placeholder="例如 UI-20261230-001"
              autoComplete="off"
            />

            <label htmlFor="order-no">订单号</label>
            <input
              id="order-no"
              value={form.orderNo}
              onChange={(event) => setForm({ ...form, orderNo: event.target.value })}
              placeholder="例如 ORD-20261230-001"
              autoComplete="off"
            />

            <label htmlFor="region-code">目的关区</label>
            <select
              id="region-code"
              value={form.regionCode}
              onChange={(event) => setForm({ ...form, regionCode: event.target.value })}
            >
              {regions.map((region) => (
                <option key={region.code} value={region.code}>
                  {region.name}（限额 {formatMoney(region.max_declared_value_cents)}）
                </option>
              ))}
            </select>

            <label htmlFor="hs-code">商品编码</label>
            <select
              id="hs-code"
              value={form.hsCode}
              onChange={(event) => setForm({ ...form, hsCode: event.target.value })}
            >
              {hsCodes.map((hs) => (
                <option key={hs.code} value={hs.code}>
                  {hs.code} · {hs.name} · 税率 {formatRate(hs.tax_rate_bp)}
                </option>
              ))}
            </select>

            <div className="field-row">
              <div>
                <label htmlFor="amount-yuan">申报金额（元）</label>
                <input
                  id="amount-yuan"
                  inputMode="decimal"
                  value={form.amountYuan}
                  onChange={(event) => setForm({ ...form, amountYuan: event.target.value })}
                />
              </div>
              <div>
                <label htmlFor="business-date">业务日期</label>
                <input
                  id="business-date"
                  type="date"
                  value={form.businessDate}
                  onChange={(event) => setForm({ ...form, businessDate: event.target.value })}
                />
              </div>
            </div>

            <label className="checkbox-row" htmlFor="save-draft">
              <input
                id="save-draft"
                type="checkbox"
                checked={form.draft}
                onChange={(event) => setForm({ ...form, draft: event.target.checked })}
              />
              <span>仅保存草稿，稍后手工提交</span>
            </label>

            {formError && (
              <div className="alert alert-error" role="alert">
                {formError}
              </div>
            )}

            <button className="primary-button" type="submit" disabled={submitting}>
              {submitting ? "正在提交…" : form.draft ? "保存草稿" : "提交申报"}
            </button>
          </form>

          {notice && (
            <div className="submission-result" role="status">
              <div className="result-title">
                {notice.idempotent_replay ? "重复提交，已返回原受理结果" : form.draft ? "草稿已保存" : "申报已提交"}
              </div>
              <dl>
                <div>
                  <dt>批次受理号</dt>
                  <dd>{notice.receipt_no ?? "待提交"}</dd>
                </div>
                <div>
                  <dt>申报份数</dt>
                  <dd>{notice.piece_count} 份</dd>
                </div>
                <div>
                  <dt>批次状态</dt>
                  <dd>
                    <StatusBadge status={notice.status} />
                  </dd>
                </div>
              </dl>
              {notice.piece_count > 1 && (
                <p className="split-note">金额超过关区限额，已自动拆为 {notice.piece_count} 份，金额合计保持不变。</p>
              )}
              <div className="piece-list">
                {notice.declarations.map((piece) => (
                  <button
                    type="button"
                    className="piece-row"
                    key={piece.declaration_no}
                    onClick={() => setSelected(piece)}
                  >
                    <span>第 {piece.piece_no} 份</span>
                    <strong>{formatMoney(piece.declared_value_cents)}</strong>
                    <em>{STATUS_LABELS[piece.status]}</em>
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>

        <section className="card list-card" aria-label="申报列表">
          <div className="card-heading list-heading">
            <div>
              <span className="eyebrow">申报台账</span>
              <h2>最近申报</h2>
            </div>
            <div className="filters">
              <label htmlFor="status-filter" className="sr-only">
                状态筛选
              </label>
              <select
                id="status-filter"
                aria-label="状态筛选"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
              >
                <option value="">全部状态</option>
                {STATUS_OPTIONS.map((status) => (
                  <option key={status} value={status}>
                    {STATUS_LABELS[status]}
                  </option>
                ))}
              </select>
              <label htmlFor="region-filter" className="sr-only">
                关区筛选
              </label>
              <select
                id="region-filter"
                aria-label="关区筛选"
                value={regionFilter}
                onChange={(event) => setRegionFilter(event.target.value)}
              >
                <option value="">全部关区</option>
                {regions.map((region) => (
                  <option key={region.code} value={region.code}>
                    {region.name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="ghost-button"
                onClick={() => {
                  void fetchList();
                  setToast("列表已刷新");
                }}
              >
                刷新列表
              </button>
            </div>
          </div>

          {loadError && (
            <div className="alert alert-error" role="alert">
              {loadError}
            </div>
          )}
          {toast && (
            <div className="alert alert-info" role="status">
              {toast}
            </div>
          )}

          <div className="table-wrap" aria-busy={loading}>
            <table>
              <thead>
                <tr>
                  <th>申报单号</th>
                  <th>订单号</th>
                  <th>金额</th>
                  <th>状态</th>
                  <th>版本</th>
                </tr>
              </thead>
              <tbody>
                {declarations.map((item) => (
                  <tr key={item.declaration_no} className={selected?.declaration_no === item.declaration_no ? "selected-row" : ""}>
                    <td>
                      <button
                        type="button"
                        className="row-link"
                        aria-label={`查看 ${item.declaration_no}`}
                        aria-pressed={selected?.declaration_no === item.declaration_no}
                        onClick={() => setSelected(item)}
                      >
                        {item.declaration_no}
                      </button>
                    </td>
                    <td>{item.order_no}</td>
                    <td className="money-cell">{formatMoney(item.declared_value_cents)}</td>
                    <td>
                      <StatusBadge status={item.status} />
                    </td>
                    <td>v{item.version}</td>
                  </tr>
                ))}
                {!loading && declarations.length === 0 && (
                  <tr>
                    <td colSpan={5} className="empty-cell">
                      当前筛选条件下没有申报单
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
            {loading && <div className="loading-stripe">正在读取申报台账…</div>}
          </div>
          <div className="table-footer">
            <span>共 {total} 条，当前显示最近 {declarations.length} 条</span>
            <span>点击申报单号查看右侧详情</span>
          </div>
        </section>

        <aside className="card detail-card" aria-label="申报详情">
          <div className="card-heading">
            <div>
              <span className="eyebrow">单票详情</span>
              <h2>{selected ? "申报详情" : "尚未选择申报单"}</h2>
            </div>
            {selected && <StatusBadge status={selected.status} />}
          </div>

          {!selected ? (
            <div className="empty-detail">
              <div className="empty-illustration">CK</div>
              <p>从中间台账选择一张申报单，或在左侧提交新的清关申报。</p>
              <ul>
                <li>查看受理号与回执版本</li>
                <li>核对试算税费与平台税费差异</li>
                <li>查验中的申报可补资料重提</li>
              </ul>
            </div>
          ) : (
            <div className="detail-body">
              <div className="detail-hero">
                <span>申报单号</span>
                <strong>{selected.declaration_no}</strong>
                <p>第 {selected.piece_no} / {selected.piece_count} 份</p>
              </div>
              <dl className="detail-grid">
                <div>
                  <dt>申报号</dt>
                  <dd>{selected.submission_no}</dd>
                </div>
                <div>
                  <dt>订单号</dt>
                  <dd>{selected.order_no}</dd>
                </div>
                <div>
                  <dt>目的关区</dt>
                  <dd>{regionNames[selected.region_code] ?? selected.region_code}</dd>
                </div>
                <div>
                  <dt>商品编码</dt>
                  <dd>{selected.hs_code}</dd>
                </div>
                <div>
                  <dt>商品名称</dt>
                  <dd>{selectedHs?.name ?? "—"}</dd>
                </div>
                <div>
                  <dt>税率</dt>
                  <dd>{selectedHs ? formatRate(selectedHs.tax_rate_bp) : "—"}</dd>
                </div>
                <div>
                  <dt>申报金额</dt>
                  <dd>{formatMoney(selected.declared_value_cents)}</dd>
                </div>
                <div>
                  <dt>版本</dt>
                  <dd>第 {selected.version} 版</dd>
                </div>
                <div>
                  <dt>受理号</dt>
                  <dd>{selected.receipt_no ?? "待平台受理"}</dd>
                </div>
                <div>
                  <dt>业务日期</dt>
                  <dd>{selected.business_date}</dd>
                </div>
                <div>
                  <dt>试算税费</dt>
                  <dd>{formatMoney(selected.expected_tax_cents)}</dd>
                </div>
                <div>
                  <dt>平台税费</dt>
                  <dd>{formatMoney(selected.platform_tax_cents)}</dd>
                </div>
                <div>
                  <dt>税费差异</dt>
                  <dd className={selected.tax_difference_cents !== 0 ? "diff" : ""}>
                    {formatMoney(selected.tax_difference_cents)}
                  </dd>
                </div>
                <div>
                  <dt>补资料截止</dt>
                  <dd>{formatUtc(selected.supplement_due_at)}</dd>
                </div>
              </dl>
              {selected.status === "draft" && (
                <button type="button" className="primary-button detail-action" onClick={() => void submitDraft()}>
                  提交这张草稿
                </button>
              )}
              <div className="detail-note">
                状态与版本只由验签回执推进；页面不会直接改写状态机。
              </div>
            </div>
          )}
        </aside>
      </main>
    </div>
  );
}
