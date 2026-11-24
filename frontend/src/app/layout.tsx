import type { Metadata, Viewport } from "next";
import {
  Roboto,
  Roboto_Condensed,
  Roboto_Mono,
} from "next/font/google";
import { Providers } from "./providers";
import "./globals.css";

const roboto = Roboto({
  variable: "--font-roboto",
  subsets: ["latin"],
  weight: ["400", "500", "700"],
  display: "swap",
});

const robotoCondensed = Roboto_Condensed({
  variable: "--font-roboto-condensed",
  subsets: ["latin"],
  weight: ["600", "700", "800", "900"],
  display: "swap",
});

const robotoMono = Roboto_Mono({
  variable: "--font-roboto-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "PaLaro — NBA Predictions",
  description: "NBA game outcome predictions powered by XGBoost.",
  applicationName: "PaLaro",
  appleWebApp: {
    capable: true,
    title: "PaLaro",
    statusBarStyle: "default",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#0b1b3a" },
    { media: "(prefers-color-scheme: dark)", color: "#0a1220" },
  ],
};

// Applies the stored theme before first paint so there is no flash of the
// wrong color scheme. Kept inline and tiny on purpose.
const THEME_SCRIPT = `(function(){try{var s=localStorage.getItem("palaro-theme");var d=window.matchMedia("(prefers-color-scheme: dark)").matches;var t=s||(d?"dark":"light");document.documentElement.classList.add(t);}catch(e){}})();`;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${roboto.variable} ${robotoCondensed.variable} ${robotoMono.variable} h-full antialiased`}
      suppressHydrationWarning
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="min-h-full flex flex-col">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
