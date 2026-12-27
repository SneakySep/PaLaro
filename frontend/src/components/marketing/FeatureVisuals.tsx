import { TeamBadge } from "@/components/ui/TeamBadge";
import { teamColor } from "@/lib/teamColors";

/**
 * Illustrative product visuals for the landing page's feature rows.
 * All numbers are sample values; the layout mirrors the real workspace.
 */

function VisualShell({
  title,
  meta,
  footer,
  children,
}: {
  title: string;
  meta: string;
  footer: string;
  children: React.ReactNode;
}) {
  return (
    <div className="panel overflow-hidden">
      <div className="flex items-center justify-between gap-3 border-b border-line bg-surface-muted/40 px-4 py-2.5">
        <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
          {title}
        </span>
        <span className="text-[11px] text-muted">{meta}</span>
      </div>
      {children}
      <div className="border-t border-line bg-surface-muted/25 px-4 py-2 text-[11px] leading-4 text-muted">
        {footer}
      </div>
    </div>
  );
}

const BOARD_GAMES = [
  { away: "BOS", home: "NYK", awayPct: 37, homePct: 63, awayOdds: "2.70", homeOdds: "1.59" },
  { away: "LAL", home: "DEN", awayPct: 55, homePct: 45, awayOdds: "1.82", homeOdds: "2.22" },
];

export function GameBoardVisual() {
  return (
    <VisualShell
      title="Win probability · fair odds"
      meta="Next 7 days · US Eastern"
      footer="Fair odds are 1 ÷ probability. Model version and data cutoff ride on every card."
    >
      <div className="divide-y divide-line">
        {BOARD_GAMES.map((game) => {
          const away = teamColor(game.away);
          const home = teamColor(game.home);
          return (
            <div key={game.home} className="px-4 py-3.5 sm:px-5">
              <div className="flex items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                  <TeamBadge abbr={game.away} size="sm" />
                  <span className="text-[12px] font-semibold text-muted">
                    {game.away}
                  </span>
                  <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">
                    at
                  </span>
                  <TeamBadge abbr={game.home} size="sm" />
                  <span className="text-[12px] font-bold text-ink">
                    {game.home}
                  </span>
                </div>
                <span className="stat-value text-[24px] text-ink">
                  {game.homePct}
                  <span className="ml-0.5 font-sans text-[12px] font-medium text-muted">
                    %
                  </span>
                </span>
              </div>

              <div className="mt-2.5 flex h-2.5 gap-px overflow-hidden rounded-[3px]">
                <span
                  style={{
                    width: `${game.awayPct}%`,
                    backgroundColor: away.primary,
                  }}
                />
                <span
                  className="flex-1"
                  style={{ backgroundColor: home.primary }}
                />
              </div>
              <div className="mt-1.5 flex items-baseline justify-between gap-3 text-[11px] text-muted">
                <span>
                  <span className="font-semibold text-ink">
                    {game.away} {game.awayPct}%
                  </span>{" "}
                  · Fair {game.awayOdds}
                </span>
                <span className="text-right">
                  <span className="font-semibold text-ink">
                    {game.home} {game.homePct}%
                  </span>{" "}
                  · Fair {game.homeOdds}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </VisualShell>
  );
}

const PROP_MARKETS = [
  { stat: "PTS", line: "Over 27.5", proj: "29.1", prob: "61%", selected: true },
  { stat: "REB", line: "Under 8.5", proj: "8.1", prob: "56%", selected: false },
  { stat: "AST", line: "Over 4.5", proj: "4.8", prob: "54%", selected: false },
  { stat: "3PM", line: "Over 2.5", proj: "2.7", prob: "52%", selected: false },
  { stat: "PRA", line: "Over 41.5", proj: "42.0", prob: "53%", selected: false },
];

export function PropsVisual() {
  return (
    <VisualShell
      title="Player props"
      meta="J. Tatum · BOS · 5 markets"
      footer="The actionable line leads. Projection and model probability sit underneath; book price appears when the line matches the sportsbook."
    >
      <div className="flex items-center gap-2.5 border-b border-line px-4 py-3 sm:px-5">
        <TeamBadge abbr="BOS" size="sm" />
        <div className="min-w-0">
          <p className="text-[13px] font-semibold text-ink">Jayson Tatum</p>
          <p className="text-[11px] text-muted">
            BOS · Forward · tonight vs NYK
          </p>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-1.5 p-4 sm:grid-cols-5 sm:px-5">
        {PROP_MARKETS.map((market) => (
          <div
            key={market.stat}
            className={`flex min-w-0 flex-col justify-between rounded-lg border px-2 py-2 ${
              market.selected
                ? "border-court bg-court-soft ring-1 ring-court/20"
                : "border-line bg-surface"
            }`}
          >
            <span className="flex items-center justify-between gap-1">
              <span className="text-[11px] font-bold uppercase tracking-[0.08em] text-muted">
                {market.stat}
              </span>
              {market.selected && (
                <span className="h-1.5 w-1.5 rounded-full bg-court" aria-hidden="true" />
              )}
            </span>
            <span className="font-display mt-2 text-[18px] font-extrabold leading-none text-ink">
              {market.line}
            </span>
            <span className="mt-2 flex items-baseline justify-between gap-1 text-[11px] tabular-nums text-muted">
              <span className="whitespace-nowrap">Proj {market.proj}</span>
              <span className="font-semibold text-ink">{market.prob}</span>
            </span>
          </div>
        ))}
      </div>
    </VisualShell>
  );
}

export function ParlayVisual() {
  return (
    <VisualShell
      title="Parlay lab · 2-leg SGP"
      meta="Same-game legs"
      footer="Fair 2.51 · Book 2.60 · EV +3.5%. Independent multiplication would have underpriced this slip at 35.4%."
    >
      <div className="p-4 sm:px-5">
        <ul className="flex flex-col gap-2">
          {[
            { name: "J. Tatum", market: "Over 27.5 PTS", prob: "61%" },
            { name: "D. Booker", market: "Over 24.5 PTS", prob: "58%" },
          ].map((leg) => (
            <li
              key={leg.name}
              className="flex items-center justify-between gap-3 rounded-lg border border-line bg-surface px-3 py-2.5"
            >
              <span className="flex min-w-0 items-center gap-2.5">
                <span className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-[4px] bg-court text-white">
                  <svg
                    width="10"
                    height="10"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="3.4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M20 6L9 17l-5-5" />
                  </svg>
                </span>
                <span className="truncate text-[12px] text-ink">
                  <span className="font-semibold">{leg.name}</span>{" "}
                  <span className="text-muted">{leg.market}</span>
                </span>
              </span>
              <span className="shrink-0 font-display text-[13px] font-bold tabular-nums text-ink">
                {leg.prob}
              </span>
            </li>
          ))}
        </ul>

        <div className="mt-4 flex flex-col gap-2.5">
          <div>
            <div className="flex items-baseline justify-between gap-2 text-[11px]">
              <span className="text-muted">
                Multiplied independently
              </span>
              <span className="font-semibold tabular-nums text-muted">35.4%</span>
            </div>
            <div className="mt-1 h-1.5 rounded-full bg-surface-muted">
              <div className="h-1.5 w-[35.4%] rounded-full bg-line-strong" />
            </div>
          </div>
          <div>
            <div className="flex items-baseline justify-between gap-2 text-[11px]">
              <span className="font-semibold text-ink">
                PaLaro joint estimate
              </span>
              <span className="font-semibold tabular-nums text-court">39.8%</span>
            </div>
            <div className="mt-1 h-1.5 rounded-full bg-surface-muted">
              <div className="h-1.5 w-[39.8%] rounded-full bg-court" />
            </div>
          </div>
        </div>
      </div>
    </VisualShell>
  );
}

export function ArchiveVisual() {
  const rows = [
    { date: "Mar 14", game: "BOS 112 – 104 NYK", pick: "BOS 63%", hit: true },
    { date: "Mar 14", game: "DEN 108 – 115 LAL", pick: "LAL 55%", hit: true },
    { date: "Mar 13", game: "MIA 99 – 106 PHI", pick: "PHI 58%", hit: false },
  ];
  return (
    <VisualShell
      title="Archive · model history"
      meta="CSV export on paid plans"
      footer="Every completed game keeps its closing probability, so you can export the slate or full history and check the model yourself."
    >
      <div className="divide-y divide-line">
        <div className="hidden grid-cols-[56px_minmax(0,1fr)_84px_60px] gap-2 bg-surface-muted/25 px-4 py-1.5 text-[11px] font-bold uppercase tracking-[0.1em] text-muted sm:grid sm:px-5">
          <span>Date</span>
          <span>Final</span>
          <span className="text-right">Model</span>
          <span className="text-right">Result</span>
        </div>
        {rows.map((row) => (
          <div
            key={row.game}
            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 px-4 py-2.5 sm:grid-cols-[56px_minmax(0,1fr)_84px_60px] sm:px-5"
          >
            <span className="hidden text-[11px] tabular-nums text-muted sm:inline">
              {row.date}
            </span>
            <span className="min-w-0 truncate text-[12px] font-medium text-ink">
              <span className="mr-2 text-[11px] text-muted sm:hidden">
                {row.date}
              </span>
              {row.game}
            </span>
            <span className="hidden text-right text-[11px] tabular-nums text-muted sm:inline">
              {row.pick}
            </span>
            <span
              className={`justify-self-end rounded px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-[0.08em] ${
                row.hit
                  ? "bg-positive-soft text-positive"
                  : "bg-signal-soft text-signal"
              }`}
            >
              {row.hit ? "Hit" : "Miss"}
            </span>
          </div>
        ))}
      </div>
    </VisualShell>
  );
}

export const FEATURE_VISUALS = [
  GameBoardVisual,
  PropsVisual,
  ParlayVisual,
  ArchiveVisual,
] as const;
