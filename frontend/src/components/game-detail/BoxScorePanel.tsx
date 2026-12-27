"use client";

import { Fragment, useId, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { GameBoxPlayer, GameDetail } from "@/lib/types";
import { TeamBadge } from "../ui/TeamBadge";
import { formatCount, formatMinutes, formatShooting } from "./formatters";
import { StatCell } from "./primitives";

export function BoxScoreTable({ players }: { players: GameBoxPlayer[] }) {
  const [expanded, setExpanded] = useState<number | null>(null);
  const [showDnp, setShowDnp] = useState(false);

  const played = useMemo(
    () => players.filter((player) => player.did_play),
    [players]
  );
  const dnp = useMemo(
    () => players.filter((player) => !player.did_play),
    [players]
  );
  const rows = showDnp ? players : played;

  const totals = useMemo(
    () =>
      played.reduce(
        (sum, player) => ({
          minutes: sum.minutes + (player.minutes ?? 0),
          points: sum.points + (player.points ?? 0),
          rebounds: sum.rebounds + (player.rebounds ?? 0),
          assists: sum.assists + (player.assists ?? 0),
          threes: sum.threes + (player.fg3_made ?? 0),
        }),
        { minutes: 0, points: 0, rebounds: 0, assists: 0, threes: 0 }
      ),
    [played]
  );

  if (players.length === 0) {
    return (
      <p className="rounded-lg border border-dashed border-line-strong bg-surface-muted/30 px-4 py-5 text-center text-[11.5px] text-muted">
        No player lines were recorded for this team.
      </p>
    );
  }

  return (
    <div>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[460px] border-collapse text-[11.5px]">
          <thead>
            <tr className="border-b border-line bg-surface-muted/40 text-[11px] uppercase tracking-[0.12em] text-muted">
              <th scope="col" className="px-2.5 py-2 text-left font-bold">
                Player
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                Min
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                Pts
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                Reb
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                Ast
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                3PM
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((player) => {
              const isOpen = expanded === player.player_id;
              return (
                <Fragment key={player.player_id}>
                  <tr
                    className={`transition-colors ${
                      player.did_play
                        ? "hover:bg-surface-muted/40"
                        : "opacity-60"
                    }`}
                  >
                    <td className="px-2.5 py-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          setExpanded(isOpen ? null : player.player_id)
                        }
                        aria-expanded={isOpen}
                        aria-controls={`box-detail-${player.player_id}`}
                        className="flex w-full min-w-0 items-center gap-1.5 text-left font-medium text-ink"
                      >
                        <span className="truncate">{player.name}</span>
                        {!player.did_play && (
                          <span className="shrink-0 rounded border border-line px-1 py-px text-[11px] font-bold uppercase tracking-[0.08em] text-muted">
                            DNP
                          </span>
                        )}
                        <svg
                          width="9"
                          height="9"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2.4"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          aria-hidden="true"
                          className={`ml-auto shrink-0 text-muted transition-transform ${
                            isOpen ? "rotate-180" : ""
                          }`}
                        >
                          <path d="M6 9l6 6 6-6" />
                        </svg>
                      </button>
                    </td>
                    <StatCell value={formatMinutes(player.minutes)} />
                    <StatCell value={formatCount(player.points)} strong />
                    <StatCell value={formatCount(player.rebounds)} />
                    <StatCell value={formatCount(player.assists)} />
                    <StatCell value={formatCount(player.fg3_made)} />
                  </tr>
                  {isOpen && (
                    <tr id={`box-detail-${player.player_id}`}>
                      <td
                        colSpan={6}
                        className="bg-surface-muted/30 px-2.5 py-2.5"
                      >
                        <dl className="grid grid-cols-3 gap-x-4 gap-y-2 text-[12px] sm:grid-cols-6">
                          {[
                            {
                              label: "FG",
                              value: formatShooting(
                                player.fg_made,
                                player.fg_att
                              ),
                            },
                            {
                              label: "3P",
                              value: formatShooting(
                                player.fg3_made,
                                player.fg3_att
                              ),
                            },
                            {
                              label: "FT",
                              value: formatShooting(
                                player.ft_made,
                                player.ft_att
                              ),
                            },
                            {
                              label: "STL",
                              value: formatCount(player.steals),
                            },
                            {
                              label: "BLK",
                              value: formatCount(player.blocks),
                            },
                            {
                              label: "TO",
                              value: formatCount(player.turnovers),
                            },
                            {
                              label: "PF",
                              value: formatCount(player.personal_fouls),
                            },
                            {
                              label: "PRA",
                              value: formatCount(player.pra),
                            },
                          ].map((item) => (
                            <div key={item.label}>
                              <dt className="text-[11px] font-bold uppercase tracking-[0.1em] text-muted">
                                {item.label}
                              </dt>
                              <dd className="mt-0.5 font-medium tabular-nums text-ink">
                                {item.value}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
          {played.length > 0 && (
            <tfoot>
              <tr className="border-t border-line bg-surface-muted/40 text-[11px]">
                <th
                  scope="row"
                  className="px-2.5 py-2 text-left font-bold uppercase tracking-[0.1em] text-muted"
                >
                  Team totals
                </th>
                <td className="px-2 py-2 text-right tabular-nums text-muted">
                  {formatMinutes(totals.minutes)}
                </td>
                <td className="px-2 py-2 text-right font-semibold tabular-nums text-ink">
                  {totals.points}
                </td>
                <td className="px-2 py-2 text-right tabular-nums text-muted">
                  {totals.rebounds}
                </td>
                <td className="px-2 py-2 text-right tabular-nums text-muted">
                  {totals.assists}
                </td>
                <td className="px-2 py-2 text-right tabular-nums text-muted">
                  {totals.threes}
                </td>
              </tr>
            </tfoot>
          )}
        </table>
      </div>

      {dnp.length > 0 && (
        <button
          type="button"
          onClick={() => setShowDnp((current) => !current)}
          aria-pressed={showDnp}
          className="mt-2 text-[12px] font-semibold text-link transition-colors hover:text-ink"
        >
          {showDnp
            ? "Hide players who did not play"
            : `Show ${dnp.length} player${dnp.length === 1 ? "" : "s"} who did not play`}
        </button>
      )}
    </div>
  );
}

export function BoxScorePanel({ detail }: { detail: GameDetail }) {
  const box = detail.box_score;
  const [side, setSide] = useState<"away" | "home">(() =>
    box && box.away.length === 0 && box.home.length > 0 ? "home" : "away"
  );
  const panelId = useId();
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  if (!box) {
    return (
      <p className="rounded-lg border border-dashed border-line-strong bg-surface-muted/30 px-4 py-5 text-center text-[11.5px] leading-relaxed text-muted">
        The box score for this game has not been synced yet. Final player lines
        usually appear within a few hours of the game ending.
      </p>
    );
  }

  const players = side === "home" ? box.home : box.away;
  const options = [
    { key: "away" as const, abbr: detail.away_team },
    { key: "home" as const, abbr: detail.home_team },
  ];

  return (
    <div>
      <div
        role="tablist"
        aria-label="Box score team"
        className="mb-2.5 inline-flex rounded-lg border border-line bg-surface p-0.5"
      >
        {options.map((option, index) => {
          const active = side === option.key;
          const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
            let next = index;
            if (event.key === "ArrowRight") {
              next = (index + 1) % options.length;
            } else if (event.key === "ArrowLeft") {
              next = (index - 1 + options.length) % options.length;
            } else if (event.key === "Home") {
              next = 0;
            } else if (event.key === "End") {
              next = options.length - 1;
            } else {
              return;
            }
            event.preventDefault();
            setSide(options[next].key);
            tabRefs.current[next]?.focus();
          };
          return (
            <button
              key={option.key}
              ref={(element) => {
                tabRefs.current[index] = element;
              }}
              type="button"
              role="tab"
              id={`${panelId}-${option.key}-tab`}
              aria-selected={active}
              aria-controls={`${panelId}-panel`}
              tabIndex={active ? 0 : -1}
              onClick={() => setSide(option.key)}
              onKeyDown={onKeyDown}
              className={`tap flex min-h-10 items-center gap-1.5 rounded-md px-3 py-2 text-[11.5px] font-bold uppercase tracking-[0.08em] transition-colors ${
                active
                  ? "bg-league text-league-ink"
                  : "text-muted hover:text-ink"
              }`}
            >
              <TeamBadge abbr={option.abbr} size="xs" />
              {option.abbr}
            </button>
          );
        })}
      </div>
      <div
        id={`${panelId}-panel`}
        role="tabpanel"
        aria-labelledby={`${panelId}-${side}-tab`}
      >
        <BoxScoreTable
          key={`${detail.game_id}-${side}`}
          players={players}
        />
      </div>
    </div>
  );
}
