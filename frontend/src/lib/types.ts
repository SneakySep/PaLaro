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
  value: number;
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
  n_features: number;
  trained_at: string | null;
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

export interface GameProps {
  game_id: string;
  date: string;
  home_team: string;
  away_team: string;
  home_name: string;
  away_name: string;
  players: PlayerProps[];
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
  | "scheduled"
  | "expired"
  | "suspended";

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
  email_error?: string | null;
}

export interface AdminSettings {
  email_configured: boolean;
  billing_enabled: boolean;
  public_app_url: string;
}

export interface BillingCatalog {
  enabled: boolean;
  access_days: number;
  current_plan_key: PlanKey | null;
  plans: Plan[];
}

export interface BillingCheckout {
  checkout_url: string;
  session_id: string;
  plan_key: PlanKey;
  amount_cents: number;
  currency: string;
  access_days: number;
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

export interface AdminSystemHealth {
  generated_at: string;
  overall: AdminHealthStatus;
  scoreboard: AdminScoreboardHealth;
  odds: AdminOddsHealth;
  scheduler: AdminSchedulerHealth;
  models: AdminModelsHealth;
  accounts: AdminAccountHealth;
}
