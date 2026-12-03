import type {
  Account,
  AccountSession,
  AdminAccount,
  AdminAccountDetail,
  AdminFunnel,
  AdminInvoiceRow,
  AdminRevenue,
  AdminSettings,
  AdminSubscriptionRow,
  AdminSystemHealth,
  AdminWaitlistEntry,
  AdminWebhookEvent,
  AuditEvent,
  AuthResponse,
  BillingCatalog,
  BillingCheckout,
  BillingHistory,
  Game,
  GameDetail,
  HealthResponse,
  InviteResponse,
  ModelMetrics,
  ParlayRequest,
  ParlayResponse,
  Plan,
  PlayerRecentGame,
  PropDates,
  PropsSlate,
  PublicConfig,
  PublicModel,
  PublicPreview,
  Season,
  Team,
  TeamDetail,
  TeamRanking,
  TwoFactorChallenge,
  TwoFactorSetup,
  UpcomingPrediction,
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const CSRF_COOKIE = "palaro_csrf";

/** Error carrying the HTTP status plus the API's `detail` message when present. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly detail: unknown;

  constructor(
    status: number,
    message: string,
    code: string | null = null,
    detail: unknown = null
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const prefix = `${name}=`;
  for (const chunk of document.cookie.split(";")) {
    const value = chunk.trim();
    if (value.startsWith(prefix)) {
      return decodeURIComponent(value.slice(prefix.length));
    }
  }
  return null;
}

interface RequestOptions {
  /** Set to false for login/activation calls that intentionally probe a session. */
  notifyUnauthorized?: boolean;
}

/**
 * Every API call is cookie-authenticated. Mutations also send the readable
 * CSRF cookie as a header so the backend can enforce the double-submit check.
 */
export async function apiFetch(
  path: string,
  init: RequestInit = {},
  options: RequestOptions = {}
): Promise<Response> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      method,
      headers,
      credentials: "include",
    });
  } catch {
    throw new ApiError(0, "The API is unreachable. Check your connection.");
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code: string | null = null;
    let detail: unknown = null;
    try {
      const body = (await response.json()) as { detail?: unknown };
      detail = body.detail ?? null;
      if (typeof body.detail === "string" && body.detail.trim()) {
        message = body.detail;
      } else if (body.detail && typeof body.detail === "object") {
        const shape = body.detail as { code?: unknown; message?: unknown };
        if (typeof shape.message === "string" && shape.message.trim()) {
          message = shape.message;
        }
        if (typeof shape.code === "string") code = shape.code;
      }
    } catch {
      // Keep the generic status message when the body is not JSON.
    }

    if (response.status === 401 && options.notifyUnauthorized !== false) {
      window.dispatchEvent(new Event("palaro:unauthorized"));
    }
    throw new ApiError(response.status, message, code, detail);
  }
  return response;
}

async function apiJson<T>(
  path: string,
  init?: RequestInit,
  options?: RequestOptions
): Promise<T> {
  const response = await apiFetch(path, init, options);
  return (await response.json()) as T;
}

function jsonBody(body: unknown): RequestInit {
  return {
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export async function getHealth(): Promise<HealthResponse> {
  return apiJson<HealthResponse>("/health");
}

export interface GameFilters {
  status?: string;
  team?: string;
  season?: number;
  dateFrom?: string;
  dateTo?: string;
  limit?: number;
  offset?: number;
}

export interface GamesPage {
  games: Game[];
  /** Total matching rows, independent of the current limit/offset. */
  total: number;
}

export async function getGames(filters: GameFilters = {}): Promise<GamesPage> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.team) params.set("team", filters.team);
  if (filters.season != null) params.set("season", String(filters.season));
  if (filters.dateFrom) params.set("date_from", filters.dateFrom);
  if (filters.dateTo) params.set("date_to", filters.dateTo);
  if (filters.limit != null) params.set("limit", String(filters.limit));
  if (filters.offset != null) params.set("offset", String(filters.offset));
  const qs = params.toString();

  const res = await apiFetch(`/api/v1/games${qs ? `?${qs}` : ""}`);
  const games = (await res.json()) as Game[];
  const header = res.headers.get("X-Total-Count");
  const parsedTotal = header != null ? Number(header) : Number.NaN;
  return {
    games,
    total: Number.isFinite(parsedTotal) ? parsedTotal : games.length,
  };
}

export async function getGameDetail(gameId: string): Promise<GameDetail> {
  return apiJson<GameDetail>(
    `/api/v1/games/${encodeURIComponent(gameId)}`
  );
}

export async function getTeams(): Promise<Team[]> {
  return apiJson<Team[]>("/api/v1/teams");
}

export async function getTeamDetail(
  abbr: string,
  season?: number,
  allSeasons = false
): Promise<TeamDetail> {
  const params = new URLSearchParams();
  if (season != null) params.set("season", String(season));
  if (allSeasons) params.set("all_seasons", "true");
  const qs = params.toString();
  return apiJson<TeamDetail>(
    `/api/v1/teams/${encodeURIComponent(abbr)}${qs ? `?${qs}` : ""}`
  );
}

export async function getRankings(
  season?: number,
  conference?: "East" | "West"
): Promise<TeamRanking[]> {
  const params = new URLSearchParams();
  if (season != null) params.set("season", String(season));
  if (conference) params.set("conference", conference);
  const qs = params.toString();
  return apiJson<TeamRanking[]>(
    `/api/v1/rankings${qs ? `?${qs}` : ""}`
  );
}

export async function getModelMetrics(): Promise<ModelMetrics> {
  return apiJson<ModelMetrics>("/api/v1/model/metrics");
}

export async function getSeasons(): Promise<Season[]> {
  return apiJson<Season[]>("/api/v1/seasons");
}

export async function getUpcomingPredictions(
  days = 7
): Promise<UpcomingPrediction[]> {
  return apiJson<UpcomingPrediction[]>(
    `/api/v1/predict/upcoming?days=${days}`
  );
}

/* ---------- Player props ---------- */

export async function getPropDates(): Promise<PropDates> {
  return apiJson<PropDates>("/api/v1/props/dates");
}

export async function getProps(
  date?: string,
  gameId?: string
): Promise<PropsSlate> {
  const params = new URLSearchParams();
  if (date) params.set("date", date);
  if (gameId) params.set("game_id", gameId);
  const qs = params.toString();
  return apiJson<PropsSlate>(`/api/v1/props${qs ? `?${qs}` : ""}`);
}

export async function getPlayerRecent(
  playerId: number,
  season: number,
  before?: string,
  limit = 5
): Promise<PlayerRecentGame[]> {
  const params = new URLSearchParams({ season: String(season) });
  if (before) params.set("before", before);
  params.set("limit", String(limit));
  return apiJson<PlayerRecentGame[]>(
    `/api/v1/players/${playerId}/recent?${params.toString()}`
  );
}

export async function priceParlay(
  request: ParlayRequest
): Promise<ParlayResponse> {
  return apiJson<ParlayResponse>("/api/v1/parlay", {
    method: "POST",
    ...jsonBody(request),
  });
}

/* ---------- Authentication ---------- */

export async function login(
  email: string,
  password: string
): Promise<AuthResponse | TwoFactorChallenge> {
  return apiJson<AuthResponse | TwoFactorChallenge>(
    "/api/v1/auth/login",
    { method: "POST", ...jsonBody({ email, password }) },
    { notifyUnauthorized: false }
  );
}

export async function verifyTwoFactorLogin(
  challengeToken: string,
  code: string
): Promise<AuthResponse> {
  return apiJson<AuthResponse>(
    "/api/v1/auth/2fa/verify",
    { method: "POST", ...jsonBody({ challenge_token: challengeToken, code }) },
    { notifyUnauthorized: false }
  );
}

export async function setupTwoFactor(): Promise<TwoFactorSetup> {
  return apiJson<TwoFactorSetup>("/api/v1/auth/2fa/setup", {
    method: "POST",
  });
}

export async function enableTwoFactor(
  code: string
): Promise<{ user: Account; enabled: boolean }> {
  return apiJson<{ user: Account; enabled: boolean }>(
    "/api/v1/auth/2fa/enable",
    { method: "POST", ...jsonBody({ code }) }
  );
}

export async function disableTwoFactor(
  password: string,
  code: string
): Promise<{ user: Account; enabled: boolean }> {
  return apiJson<{ user: Account; enabled: boolean }>(
    "/api/v1/auth/2fa/disable",
    { method: "POST", ...jsonBody({ password, code }) }
  );
}

export async function activate(
  token: string,
  password: string
): Promise<AuthResponse> {
  return apiJson<AuthResponse>(
    "/api/v1/auth/activate",
    { method: "POST", ...jsonBody({ token, password }) },
    { notifyUnauthorized: false }
  );
}

export async function getMe(): Promise<AuthResponse> {
  return apiJson<AuthResponse>(
    "/api/v1/auth/me",
    undefined,
    { notifyUnauthorized: false }
  );
}

export async function logout(): Promise<void> {
  await apiJson<{ ok: boolean }>("/api/v1/auth/logout", { method: "POST" });
}

/* ---------- Billing ---------- */

export async function getBillingCatalog(): Promise<BillingCatalog> {
  return apiJson<BillingCatalog>("/api/v1/billing/plans");
}

export async function getBillingHistory(): Promise<BillingHistory> {
  return apiJson<BillingHistory>("/api/v1/billing/invoices");
}

export async function startBillingCheckout(
  planKey: string,
  method = "card",
  interval = "month"
): Promise<BillingCheckout> {
  return apiJson<BillingCheckout>("/api/v1/billing/checkout", {
    method: "POST",
    ...jsonBody({ plan_key: planKey, method, interval }),
  });
}

export async function openBillingPortal(): Promise<{ url: string }> {
  return apiJson<{ url: string }>("/api/v1/billing/portal", {
    method: "POST",
  });
}

export async function cancelBillingSubscription(): Promise<{
  status: string;
  cancel_at_period_end: boolean;
  access_expires_at: string | null;
}> {
  return apiJson("/api/v1/billing/cancel", { method: "POST" });
}

export async function resumeBillingSubscription(): Promise<{
  status: string;
  cancel_at_period_end: boolean;
}> {
  return apiJson("/api/v1/billing/resume", { method: "POST" });
}

/* ---------- Public marketing ---------- */

export async function getPublicConfig(): Promise<PublicConfig> {
  return apiJson<PublicConfig>("/api/v1/public/config");
}

export async function getPublicPlans(): Promise<{
  currency: string;
  access_days: number;
  plans: Plan[];
}> {
  return apiJson("/api/v1/public/plans");
}

export async function getPublicPreview(): Promise<PublicPreview> {
  return apiJson<PublicPreview>("/api/v1/public/preview");
}

export async function getPublicModel(): Promise<PublicModel> {
  return apiJson<PublicModel>("/api/v1/public/model");
}

export async function joinWaitlist(input: {
  email: string;
  name?: string;
  note?: string;
  source?: string;
  captcha_token?: string;
}): Promise<{ status: string; message: string }> {
  return apiJson("/api/v1/public/waitlist", {
    method: "POST",
    ...jsonBody(input),
  });
}

/* ---------- Self-serve account ---------- */

export async function signup(input: {
  email: string;
  password: string;
  name?: string;
  accept_terms: boolean;
  age_confirmed: boolean;
  marketing_opt_in?: boolean;
  captcha_token?: string;
  access_code?: string;
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
}): Promise<{ status: string; message: string }> {
  return apiJson(
    "/api/v1/auth/signup",
    { method: "POST", ...jsonBody(input) },
    { notifyUnauthorized: false }
  );
}

export async function verifyEmail(
  token: string
): Promise<{ status: string; email: string }> {
  return apiJson(
    "/api/v1/auth/verify-email",
    { method: "POST", ...jsonBody({ token }) },
    { notifyUnauthorized: false }
  );
}

export async function resendVerification(
  email: string,
  captchaToken?: string
): Promise<{ status: string; message: string }> {
  return apiJson(
    "/api/v1/auth/resend-verification",
    {
      method: "POST",
      ...jsonBody({ email, captcha_token: captchaToken }),
    },
    { notifyUnauthorized: false }
  );
}

export async function forgotPassword(
  email: string,
  captchaToken?: string
): Promise<{ status: string; message: string }> {
  return apiJson(
    "/api/v1/auth/forgot-password",
    {
      method: "POST",
      ...jsonBody({ email, captcha_token: captchaToken }),
    },
    { notifyUnauthorized: false }
  );
}

export async function resetPassword(
  token: string,
  password: string
): Promise<{ status: string; message: string }> {
  return apiJson(
    "/api/v1/auth/reset-password",
    { method: "POST", ...jsonBody({ token, password }) },
    { notifyUnauthorized: false }
  );
}

export async function acceptTerms(
  document: "terms" | "privacy",
  version: string
): Promise<{ ok: boolean; document: string; version: string }> {
  return apiJson("/api/v1/auth/accept-terms", {
    method: "POST",
    ...jsonBody({ document, version }),
  });
}

export async function deleteAccount(
  password: string,
  confirmation: string,
  reason = ""
): Promise<{ status: string; message: string }> {
  return apiJson("/api/v1/auth/delete", {
    method: "POST",
    ...jsonBody({ password, confirmation, reason }),
  });
}

export async function downloadAccountExport(): Promise<void> {
  const response = await apiFetch("/api/v1/auth/export");
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "palaro-account.json";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export async function createRecoveryCodes(): Promise<{
  codes: string[];
  message: string;
}> {
  return apiJson("/api/v1/auth/2fa/recovery-codes", { method: "POST" });
}

export async function changePassword(
  currentPassword: string,
  newPassword: string
): Promise<AuthResponse> {
  return apiJson<AuthResponse>("/api/v1/auth/change-password", {
    method: "POST",
    ...jsonBody({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
}

export async function getAccountSessions(): Promise<AccountSession[]> {
  return apiJson<AccountSession[]>("/api/v1/auth/sessions");
}

export async function revokeAccountSession(id: number): Promise<void> {
  await apiJson<{ ok: boolean }>(
    `/api/v1/auth/sessions/${id}/revoke`,
    { method: "POST" }
  );
}

/* ---------- Admin ---------- */

export async function getAdminPlans(): Promise<Plan[]> {
  return apiJson<Plan[]>("/api/v1/admin/plans");
}

export async function getAdminUsers(
  search?: string,
  status?: string
): Promise<AdminAccount[]> {
  const params = new URLSearchParams();
  if (search?.trim()) params.set("search", search.trim());
  if (status) params.set("status", status);
  const qs = params.toString();
  return apiJson<AdminAccount[]>(
    `/api/v1/admin/users${qs ? `?${qs}` : ""}`
  );
}

export async function getAdminUser(id: number): Promise<AdminAccountDetail> {
  return apiJson<AdminAccountDetail>(`/api/v1/admin/users/${id}`);
}

export async function getAdminHealth(): Promise<AdminSystemHealth> {
  return apiJson<AdminSystemHealth>("/api/v1/admin/health");
}

export async function getAdminSettings(): Promise<AdminSettings> {
  return apiJson<AdminSettings>("/api/v1/admin/settings");
}

export async function updateAdminUserNotes(
  id: number,
  notes: string
): Promise<{ user: Account; notes: string }> {
  return apiJson<{ user: Account; notes: string }>(
    `/api/v1/admin/users/${id}/notes`,
    {
      method: "PATCH",
      ...jsonBody({ notes }),
    }
  );
}

export interface CreateAccountInput {
  email: string;
  name?: string;
  plan_key: string;
  days?: number;
  expires_at?: string;
  notes?: string;
  send_email?: boolean;
}

export async function createAdminUser(
  input: CreateAccountInput
): Promise<InviteResponse> {
  return apiJson<InviteResponse>("/api/v1/admin/users", {
    method: "POST",
    ...jsonBody(input),
  });
}

export async function extendAdminUser(
  id: number,
  days: number,
  notes = ""
): Promise<{ user: Account }> {
  return apiJson<{ user: Account }>(`/api/v1/admin/users/${id}/extend`, {
    method: "POST",
    ...jsonBody({ days, notes }),
  });
}

export async function changeAdminUserPlan(
  id: number,
  planKey: string
): Promise<{ user: Account }> {
  return apiJson<{ user: Account }>(`/api/v1/admin/users/${id}/plan`, {
    method: "POST",
    ...jsonBody({ plan_key: planKey }),
  });
}

export async function suspendAdminUser(
  id: number,
  reason = ""
): Promise<{ user: Account }> {
  return apiJson<{ user: Account }>(`/api/v1/admin/users/${id}/suspend`, {
    method: "POST",
    ...jsonBody({ reason }),
  });
}

export async function reactivateAdminUser(
  id: number
): Promise<{ user: Account }> {
  return apiJson<{ user: Account }>(
    `/api/v1/admin/users/${id}/reactivate`,
    { method: "POST" }
  );
}

export async function reissueAdminInvite(
  id: number,
  sendEmail = false
): Promise<InviteResponse> {
  return apiJson<InviteResponse>(`/api/v1/admin/users/${id}/invite`, {
    method: "POST",
    ...jsonBody({ send_email: sendEmail }),
  });
}

export async function resetAdminPassword(
  id: number,
  sendEmail = false
): Promise<InviteResponse> {
  return apiJson<InviteResponse>(
    `/api/v1/admin/users/${id}/reset-password`,
    {
      method: "POST",
      ...jsonBody({ send_email: sendEmail }),
    }
  );
}

export async function revokeAdminUserSessions(id: number): Promise<void> {
  await apiJson<{ ok: boolean }>(
    `/api/v1/admin/users/${id}/revoke-sessions`,
    { method: "POST" }
  );
}

export async function getAuditEvents(limit = 50): Promise<AuditEvent[]> {
  return apiJson<AuditEvent[]>(`/api/v1/admin/audit?limit=${limit}`);
}

export async function getAdminRevenue(): Promise<AdminRevenue> {
  return apiJson<AdminRevenue>("/api/v1/admin/revenue");
}

export async function getAdminSubscriptions(
  status?: string
): Promise<AdminSubscriptionRow[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiJson<AdminSubscriptionRow[]>(
    `/api/v1/admin/subscriptions${query}`
  );
}

export async function getAdminInvoices(
  limit = 100
): Promise<AdminInvoiceRow[]> {
  return apiJson<AdminInvoiceRow[]>(`/api/v1/admin/invoices?limit=${limit}`);
}

export async function refundAdminPayment(
  paymentId: number,
  amountCents: number,
  reason = ""
): Promise<{
  id: number;
  status: string;
  amount_cents: number;
  provider_refund_id: string | null;
}> {
  return apiJson(`/api/v1/admin/payments/${paymentId}/refund`, {
    method: "POST",
    ...jsonBody({ amount_cents: amountCents, reason }),
  });
}

export async function getAdminWebhooks(
  status?: string
): Promise<AdminWebhookEvent[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiJson<AdminWebhookEvent[]>(`/api/v1/admin/webhooks${query}`);
}

export async function replayAdminWebhook(
  eventId: number
): Promise<{ applied: boolean; status: string }> {
  return apiJson(`/api/v1/admin/webhooks/${eventId}/replay`, {
    method: "POST",
  });
}

export async function getAdminWaitlist(): Promise<AdminWaitlistEntry[]> {
  return apiJson<AdminWaitlistEntry[]>("/api/v1/admin/waitlist");
}

export async function getAdminFunnel(days = 30): Promise<AdminFunnel> {
  return apiJson<AdminFunnel>(`/api/v1/admin/funnel?days=${days}`);
}
