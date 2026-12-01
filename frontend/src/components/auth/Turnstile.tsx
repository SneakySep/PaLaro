"use client";

import { useEffect, useRef } from "react";

interface TurnstileApi {
  render: (
    element: HTMLElement,
    options: {
      sitekey: string;
      callback: (token: string) => void;
      "expired-callback"?: () => void;
      "error-callback"?: () => void;
      theme?: "light" | "dark" | "auto";
      action?: string;
    }
  ) => string;
  remove: (widgetId: string) => void;
}

declare global {
  interface Window {
    turnstile?: TurnstileApi;
    __palaroTurnstile?: Promise<void>;
  }
}

function loadTurnstile(): Promise<void> {
  if (typeof window === "undefined") return Promise.resolve();
  if (window.turnstile) return Promise.resolve();
  if (window.__palaroTurnstile) return window.__palaroTurnstile;

  window.__palaroTurnstile = new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(
      'script[data-palaro-turnstile="1"]'
    );
    const script = existing ?? document.createElement("script");
    script.src =
      "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
    script.async = true;
    script.defer = true;
    script.dataset.palaroTurnstile = "1";
    script.addEventListener("load", () => resolve(), { once: true });
    script.addEventListener(
      "error",
      () => reject(new Error("Could not load the human check.")),
      { once: true }
    );
    if (!existing) document.head.appendChild(script);
  });
  return window.__palaroTurnstile;
}

/**
 * Cloudflare Turnstile, rendered explicitly.
 *
 * The widget is optional: when no site key is configured the component renders
 * nothing and the API accepts requests without a token.
 */
export function Turnstile({
  siteKey,
  onToken,
  action,
}: {
  siteKey: string | null | undefined;
  onToken: (token: string | null) => void;
  action?: string;
}) {
  const container = useRef<HTMLDivElement>(null);
  const callback = useRef(onToken);
  const widgetId = useRef<string | null>(null);

  useEffect(() => {
    callback.current = onToken;
  }, [onToken]);

  useEffect(() => {
    if (!siteKey) return;
    let cancelled = false;

    void loadTurnstile()
      .then(() => {
        if (cancelled || !container.current || !window.turnstile) return;
        widgetId.current = window.turnstile.render(container.current, {
          sitekey: siteKey,
          action,
          theme: "auto",
          callback: (token) => callback.current(token),
          "expired-callback": () => callback.current(null),
          "error-callback": () => callback.current(null),
        });
      })
      .catch(() => callback.current(null));

    return () => {
      cancelled = true;
      if (widgetId.current && window.turnstile) {
        try {
          window.turnstile.remove(widgetId.current);
        } catch {
          // The widget may already be gone after a route change.
        }
      }
      widgetId.current = null;
    };
  }, [siteKey, action]);

  if (!siteKey) return null;
  return <div ref={container} className="min-h-[65px]" />;
}
