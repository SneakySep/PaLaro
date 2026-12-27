export interface HealthResponse {
  status: string;
  app: string;
  version: string;
}

export interface PredictionResponse {
  game_id: string;
  home_team: string;
  away_team: string;
  home_win_prob: number; // 0..1
  model_version: string;
  explanations: Contribution[];
}

export interface Contribution {
  feature: string;
  label: string;
  group: string;
  /** `null` when the feature was missing for this game (e.g. a box metric). */
  value: number | null;
  /** Probability points added; positive favors the home team. */
  impact: number;
}

export interface UpcomingPrediction extends PredictionResponse {
  game_date: string; // ISO date (YYYY-MM-DD)
}

export interface Game {
  game_id: string;
  date: string;
  home_team: string;
  away_team: string;
  home_points: number | null;
  away_points: number | null;
  status: string;
  season?: number | null;
}

export interface GameBoxPlayer {
  player_id: number;
  name: string;
  did_play: boolean;
  minutes: number | null;
  points: number | null;
  rebounds: number | null;
  assists: number | null;
  steals: number | null;
  blocks: number | null;
  turnovers: number | null;
  personal_fouls: number | null;
  fg_made: number | null;
  fg_att: number | null;
  fg3_made: number | null;
  fg3_att: number | null;
  ft_made: number | null;
  ft_att: number | null;
  pra: number | null;
}

export interface GameBoxScore {
  home: GameBoxPlayer[];
  away: GameBoxPlayer[];
}

export interface MarketQuote {
  sportsbook: string;
  line: number | null;
  price: number;
  implied_probability: number;
  ev: number;
  captured_at: string;
}

export interface MarketSide {
  side: string;
  label: string;
  model_line: number | null;
  model_probability: number | null;
  fair_decimal: number | null;
  quotes: MarketQuote[];
  best: MarketQuote | null;
}

export interface MarketGroup {
  market: string;
  label: string;
  model_line: number | null;
  sides: MarketSide[];
}

export interface TeamSuggestion {
  market: string;
  label: string;
  side: string;
  side_label: string;
  line: number | null;
  model_probability: number;
  book_price: number | null;
  bookmaker: string | null;
  ev: number | null;
  reason: string;
}

export interface GameMarkets {
  model_version: string;
  trained_through: string | null;
  generated_at: string;
  margin: number;
  total: number;
  groups: MarketGroup[];
  team_suggestions: TeamSuggestion[];
}

export interface GameDetail extends Game {
  home_name: string;
  away_name: string;
  box_score: GameBoxScore | null;
  markets: GameMarkets | null;
}

export interface Team {
  id: number;
  abbr: string;
  name: string;
}

export interface Season {
  season: number;
  games: number;
}

export interface ModelMetrics {
  version: string;
  accuracy: number | null;
  log_loss: number | null;
  roc_auc: number | null;
  brier: number | null;
  calibration_error: number | null;
  calibration_slope: number | null;
  calibration_intercept: number | null;
  n_features: number;
  trained_at: string | null;
  trained_through: string | null;
}

export interface FormBucket {
  games: number;
  wins: number;
  losses: number;
  win_rate: number;
  pts_for: number;
  pts_against: number;
  margin: number;
}

export interface TeamGame {
  game_id: string;
  date: string;
  home_team: string;
  away_team: string;
  home_points: number | null;
  away_points: number | null;
  status: string;
  is_home: boolean;
  won: boolean | null;
  margin: number | null;
}

export interface TeamRanking {
  rank: number;
  team_id: number;
  abbr: string;
  name: string;
  city: string | null;
  conference: string | null;
  division: string | null;
  season: number;
  games: number;
  wins: number;
  losses: number;
  win_pct: number;
  games_back: number;
  conference_rank: number | null;
  division_rank: number | null;
  points_for: number;
  points_against: number;
  point_diff: number;
  off_rating: number;
  def_rating: number;
  net_rating: number;
  pace: number;
  efg_pct: number;
  tov_pct: number;
  ft_rate: number;
  rebound_rate: number;
  last10_wins: number;
  last10_losses: number;
  last10_net: number;
  last10_margin: number;
  streak: string | null;
  sos: number;
  power_score: number;
  trend: number;
}

export interface TeamDetail {
  abbr: string;
  name: string;
  city: string | null;
  conference: string | null;
  division: string | null;
  season: number | null;
  seasons: number[];
  overall: FormBucket;
  home: FormBucket;
  away: FormBucket;
  last10: FormBucket;
  streak: string | null;
  recent: TeamGame[];
  upcoming: TeamGame[];
  ranking: TeamRanking | null;
}

/* ---------- Player props ---------- */

export const PROP_STATS = [
  "points",
  "rebounds",
  "assists",
  "fg3_made",
  "pra",
] as const;

export type PropStat = (typeof PROP_STATS)[number];
export type PropDirection = "over" | "under";

export interface PropLine {
  line: number;
  over_probability: number;
  under_probability: number;
}

export interface PropMarket {
  stat: PropStat;
  label: string;
  projection: number;
  line: number;
  over_probability: number;
  under_probability: number;
  over_probability_with_availability: number | null;
  under_probability_with_availability: number | null;
  lines: PropLine[];
  /** "book" when a sportsbook line anchors the market, "model" otherwise. */
  line_source: "book" | "model";
  book_line: number | null;
  book_over_price: number | null;
  book_under_price: number | null;
  bookmaker: string | null;
  book_updated_at: string | null;
}

export interface PlayerProps {
  player_id: number;
  name: string;
  team: string;
  opponent: string;
  is_home: boolean;
  play_probability: number;
  projected_minutes: number;
  markets: Record<PropStat, PropMarket>;
}

export interface PlayerSuggestion {
  kind: "value" | "projection";
  player_id: number;
  name: string;
  team: string;
  opponent: string;
  stat: PropStat;
  label: string;
  direction: PropDirection;
  line: number | null;
  projection: number;
  model_probability: number;
  implied_probability: number | null;
  book_price: number | null;
  bookmaker: string | null;
  ev: number | null;
  play_probability: number;
  projected_minutes: number;
  reason: string;
}

export interface GameProps {
  game_id: string;
  date: string;
  home_team: string;
  away_team: string;
  home_name: string;
  away_name: string;
  players: PlayerProps[];
  suggestions: PlayerSuggestion[];
}

export interface PlayerRecentGame {
  game_id: string;
  date: string;
  opponent: string;
  is_home: boolean;
  did_play: boolean;
  minutes: number | null;
  points: number | null;
  rebounds: number | null;
  assists: number | null;
  fg3_made: number | null;
  pra: number | null;
}

export interface PropsSlate {
  date: string;
  model_version: string;
  generated_at: string;
  games: GameProps[];
}

export interface PropDate {
  date: string;
  games: number;
}

export interface PropDates {
  dates: PropDate[];
}

export interface PropsHealth {
  status: string;
  service: string;
  model_ready: boolean;
  model_version: string | null;
}

export interface PropLeg {
  player_id: number;
  stat: PropStat;
  line: number;
  direction: PropDirection;
}

export interface ParlayRequest {
  legs: PropLeg[];
  date?: string;
  include_availability?: boolean;
  book_odds?: number;
  draws?: number;
}

export interface ParlayLegOut extends PropLeg {
  player_name: string;
  team: string;
  opponent: string;
  stat_label: string;
  projection: number;
  probability: number;
  conditional_probability: number;
  play_probability: number;
  /** Matched book price for this leg, when the line equals a stored quote. */
  book_price: number | null;
  bookmaker: string | null;
}

export interface ParlayResponse {
  date: string;
  model_version: string;
  n_legs: number;
  draws: number;
  include_availability: boolean;
  joint_probability: number;
  fair_decimal_odds: number | null;
  book_odds: number | null;
  book_odds_source: "manual" | "market" | null;
  bookmaker: string | null;
  expected_value: number | null;
  kelly_fraction: number | null;
  legs: ParlayLegOut[];
}

/* ---------- Accounts and plans ---------- */

export type PlanKey = "starter" | "pro" | "elite" | string;
export type AccountStatus =
  | "active"
  | "pending"
  | "pending_verification"
  | "scheduled"
  | "expired"
  | "inactive"
  | "suspended"
  | "deleted";

export interface PlanFeatures {
  game_predictions: boolean;
  props: boolean;
  /** Null means the full slate. */
  prop_games: number | null;
  alternate_lines: boolean;
  parlay: boolean;
  parlay_max_legs: number;
  parlay_max_draws: number;
  archive: "recent" | "full";
  export: boolean | "slate" | "history";
  api_access: boolean;
  alerts: boolean;
  max_sessions: number;
}

export interface Plan {
  key: PlanKey;
  name: string;
  rank: number;
  price_cents: number;
  currency: string;
  features: PlanFeatures;
  max_sessions: number;
}

export interface Account {
  id: number;
  email: string;
  name: string;
  role: "user" | "admin";
  status: AccountStatus;
  stored_status: string;
  plan: Plan;
  access_starts_at: string | null;
  access_expires_at: string | null;
  days_remaining: number | null;
  last_login_at: string | null;
  created_at: string;
  must_change_password: boolean;
  two_factor_enabled: boolean;
  two_factor_required: boolean;
  email_verified: boolean;
  timezone: string;
  locale: string;
  referral_code: string | null;
}

export interface TwoFactorChallenge {
  two_factor_required: true;
  challenge_token: string;
  expires_at: string;
}

export interface TwoFactorSetup {
  secret: string;
  otpauth_uri: string;
  issuer: string;
  digits: number;
  period: number;
}

export interface AuthResponse {
  user: Account;
  csrf_token: string;
}

export interface AccountSession {
  id: number;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  ip: string | null;
  user_agent: string | null;
  current: boolean;
}

export interface AdminAccount extends Account {
  active_sessions: number;
  notes: string;
}

export interface AdminSession {
  id: number;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  ip: string | null;
  user_agent: string | null;
}

export interface AdminEntitlement {
  id: number;
  plan_key: string | null;
  plan_name: string;
  starts_at: string;
  ends_at: string | null;
  source: string;
  notes: string;
  amount_paid_cents: number | null;
  created_at: string;
}

export interface AdminInvite {
  id: number;
  purpose: string;
  created_at: string;
  expires_at: string;
  used_at: string | null;
}

export interface AdminAccountDetail extends AdminAccount {
  created_by: string | null;
  sessions: AdminSession[];
  events: AuditEvent[];
  entitlements: AdminEntitlement[];
  invites: AdminInvite[];
}

export interface InviteResponse {
  user: Account;
  invite_token: string;
  invite_expires_at: string;
  email_sent?: boolean;
  email_queued?: boolean;
  email_error?: string | null;
}

export interface AdminSettings {
  email_configured: boolean;
  billing_enabled: boolean;
  public_app_url: string;
}

export interface BillingCatalog {
  enabled: boolean;
  provider: string;
  methods: string[];
  currency: string;
  access_days: number;
  current_plan_key: PlanKey | null;
  subscription: BillingSubscription | null;
  plans: Plan[];
}

export interface BillingSubscription {
  id: number;
  provider: string;
  status: string;
  plan_id: number | null;
  current_period_start: string | null;
  current_period_end: string | null;
  cancel_at_period_end: boolean;
  canceled_at: string | null;
}

export interface BillingInvoice {
  id: number;
  number: string | null;
  status: string;
  currency: string;
  subtotal_cents: number;
  tax_cents: number;
  total_cents: number;
  amount_paid_cents: number;
  amount_refunded_cents: number;
  period_start: string | null;
  period_end: string | null;
  paid_at: string | null;
  hosted_url: string | null;
  pdf_url: string | null;
  created_at: string;
}

export interface BillingPayment {
  id: number;
  provider: string;
  method: string | null;
  status: string;
  currency: string;
  amount_cents: number;
  refunded_cents: number;
  paid_at: string | null;
}

export interface BillingHistory {
  invoices: BillingInvoice[];
  payments: BillingPayment[];
}

export interface BillingCheckout {
  checkout_url: string;
  session_id: string;
  provider: string;
  mode: "payment" | "subscription";
  plan_key: PlanKey;
  amount_cents: number;
  currency: string;
  access_days: number;
}

/* ---------- Public marketing ---------- */

export interface PublicConfig {
  app_name: string;
  support_email: string;
  signup_enabled: boolean;
  signup_requires_access_code: boolean;
  turnstile_site_key: string | null;
  minimum_age: number;
  terms_version: string;
  privacy_version: string;
  legal: {
    business_name: string;
    address: string;
    registration_number: string;
    tin: string;
  };
  billing: {
    enabled: boolean;
    provider: string;
    methods: string[];
    currency: string;
    access_days: number;
    tax_inclusive: boolean;
  };
}

export interface PublicPreviewGame {
  game_id: string;
  game_date: string;
  home_team: string;
  away_team: string;
  home_win_prob: number;
  model_version: string;
}

export interface PublicPreview {
  date: string;
  games: PublicPreviewGame[];
  preview: true;
}

export interface PublicModel {
  version: string;
  accuracy: number | null;
  log_loss: number | null;
  roc_auc: number | null;
  brier: number | null;
  calibration_error: number | null;
  trained_through: string | null;
  n_features: number;
  note: string;
}

export interface AdminRevenue {
  currency: string;
  mrr_cents: number;
  active_subscriptions: number;
  past_due_subscriptions: number;
  gross_30d_cents: number;
  refunded_30d_cents: number;
  net_30d_cents: number;
  payments_30d: number;
  refunds_30d: number;
  recent_payments: Array<{
    id: number;
    email: string | null;
    provider: string;
    method: string | null;
    status: string;
    currency: string;
    amount_cents: number;
    refunded_cents: number;
    paid_at: string | null;
  }>;
}

export interface AdminWebhookEvent {
  id: number;
  provider: string;
  event_id: string;
  event_type: string;
  status: string;
  attempts: number;
  last_error: string;
  received_at: string | null;
  processed_at: string | null;
}

export interface AdminWaitlistEntry {
  id: number;
  email: string;
  name: string;
  source: string;
  note: string;
  created_at: string | null;
}

export interface AdminSubscriptionRow {
  id: number;
  email: string | null;
  provider: string;
  status: string;
  plan_id: number | null;
  current_period_end: string | null;
  cancel_at_period_end: boolean;
  created_at: string | null;
}

export interface AdminInvoiceRow {
  id: number;
  number: string | null;
  email: string | null;
  provider: string;
  status: string;
  currency: string;
  total_cents: number;
  amount_refunded_cents: number;
  paid_at: string | null;
  created_at: string | null;
}

export interface AdminFunnel {
  days: number;
  events: Record<string, number>;
}

export interface AuditEvent {
  id: number;
  action: string;
  actor: string | null;
  target: string | null;
  details: Record<string, unknown>;
  ip: string | null;
  created_at: string;
}

export type AdminHealthStatus = "ok" | "warning" | "error";

export interface AdminHealthCheck {
  status: AdminHealthStatus;
  detail: string;
}

export interface AdminScoreboardHealth extends AdminHealthCheck {
  today_games: number;
  upcoming_games: number;
  next_game_date: string | null;
  last_final_date: string | null;
  finals_last_7_days: number;
  unfinished_past: number;
  horizon_days: number;
}

export interface AdminOddsHealth extends AdminHealthCheck {
  generated_at: string | null;
  age_hours: number | null;
  quotes: number;
  stored: number;
  events_with_quotes: number;
  unmatched_games: number;
  unmatched_players: number;
  quota_remaining: number | null;
  quota_used: number | null;
}

export interface AdminSchedulerHealth extends AdminHealthCheck {
  result: "ok" | "failed" | "running" | "unknown";
  last_started_at: string | null;
  last_finished_at: string | null;
  last_error: string | null;
  scoreboard_updates: number | null;
  odds_updates: number | null;
}

export interface AdminGameModelHealth {
  version: string | null;
  trained_at: string | null;
  age_days: number | null;
  accuracy: number | null;
  log_loss: number | null;
  roc_auc: number | null;
}

export interface AdminPlayerModelHealth {
  version: string | null;
  trained_at: string | null;
  age_days: number | null;
  availability_roc_auc: number | null;
  points_mae: number | null;
}

export interface AdminModelsHealth extends AdminHealthCheck {
  game: AdminGameModelHealth;
  player: AdminPlayerModelHealth;
}

export interface AdminAccountHealth {
  total: number;
  active: number;
  pending: number;
  scheduled: number;
  expiring_7d: number;
  expired: number;
  suspended: number;
}

export interface AdminEmailHealth extends AdminHealthCheck {
  queued: number;
  failed: number;
  sent_24h: number;
  oldest_queued_at: string | null;
  oldest_queued_minutes: number | null;
  smtp_configured: boolean;
  stuck_minutes: number;
}

export interface AdminBillingHealth extends AdminHealthCheck {
  active_subscriptions: number;
  past_due_subscriptions: number;
  failed_webhooks: number;
  stale_webhooks: number;
  failed_refunds: number;
}

export interface AdminSystemHealth {
  generated_at: string;
  overall: AdminHealthStatus;
  scoreboard: AdminScoreboardHealth;
  odds: AdminOddsHealth;
  scheduler: AdminSchedulerHealth;
  models: AdminModelsHealth;
  accounts: AdminAccountHealth;
  email: AdminEmailHealth;
  billing: AdminBillingHealth;
}
