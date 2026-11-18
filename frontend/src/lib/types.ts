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
