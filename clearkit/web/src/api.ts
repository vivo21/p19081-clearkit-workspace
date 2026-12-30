export type Status = "draft" | "submitted" | "inspecting" | "released" | "rejected" | "returned";

export interface Region {
  code: string;
  name: string;
  max_declared_value_cents: number;
}

export interface HsCode {
  code: string;
  name: string;
  tax_rate_bp: number;
  restricted_regions: string[];
}

export interface Declaration {
  declaration_no: string;
  submission_no: string;
  order_no: string;
  batch_id: number;
  region_code: string;
  hs_code: string;
  business_date: string;
  piece_no: number;
  piece_count: number;
  declared_value_cents: number;
  status: Status;
  version: number;
  receipt_no: string | null;
  expected_tax_cents: number;
  platform_tax_cents: number | null;
  tax_difference_cents: number;
  supplement_due_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Batch {
  submission_no: string;
  receipt_no: string | null;
  piece_count: number;
  status: Status;
  idempotent_replay: boolean;
  declarations: Declaration[];
}

export interface DeclarationList {
  items: Declaration[];
  total: number;
  limit: number;
  offset: number;
}

export interface CreateDeclarationInput {
  submission_no: string;
  order_no: string;
  destination_region_code: string;
  hs_code: string;
  declared_value_cents: number;
  business_date?: string;
  submit: boolean;
}

export const STATUS_LABELS: Record<Status, string> = {
  draft: "草稿",
  submitted: "已申报",
  inspecting: "查验中",
  released: "已放行",
  rejected: "已拒绝",
  returned: "已退运",
};

const API_BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "http://127.0.0.1:8227";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API_BASE + "/api/v1" + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    let message = "请求失败，请稍后重试";
    if (typeof detail === "string") message = detail;
    else if (detail && typeof detail === "object") {
      const candidate = (detail as { message?: unknown }).message;
      if (typeof candidate === "string") message = candidate;
    }
    throw new Error(message);
  }
  return body as T;
}

export const api = {
  regions: () => request<{ items: Region[] }>("/meta/regions"),
  hsCodes: () => request<{ items: HsCode[] }>("/meta/hs-codes"),
  declarations: (params: { status?: string; region?: string; limit?: number; offset?: number }) => {
    const query = new URLSearchParams();
    if (params.status) query.set("status", params.status);
    if (params.region) query.set("region", params.region);
    query.set("limit", String(params.limit ?? 50));
    query.set("offset", String(params.offset ?? 0));
    return request<DeclarationList>(`/declarations?${query.toString()}`);
  },
  create: (payload: CreateDeclarationInput) =>
    request<Batch>("/declarations", { method: "POST", body: JSON.stringify(payload) }),
  detail: (declarationNo: string) =>
    request<Declaration>(`/declarations/${encodeURIComponent(declarationNo)}`),
  submit: (declarationNo: string) =>
    request<Declaration>(`/declarations/${encodeURIComponent(declarationNo)}/submit`, {
      method: "POST",
      body: "{}",
    }),
};

export function yuanToCents(value: string): number {
  const text = value.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(text)) throw new Error("申报金额请填写最多两位小数的非负数字");
  const [whole, fraction = ""] = text.split(".");
  const cents = Number(whole) * 100 + Number((fraction + "00").slice(0, 2));
  if (!Number.isSafeInteger(cents) || cents <= 0) throw new Error("申报金额必须大于零");
  return cents;
}

export function formatMoney(cents: number | null | undefined): string {
  if (cents === null || cents === undefined) return "—";
  return "¥" + (cents / 100).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function formatRate(bp: number): string {
  return (bp / 100).toFixed(2) + "%";
}
