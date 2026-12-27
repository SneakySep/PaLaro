import { describe, expect, it } from "vitest";
import { APP_HOME, isPublicPath } from "@/lib/public-routes";

describe("public route matching", () => {
  it("treats marketing, auth, and legal routes as public", () => {
    for (const path of [
      "/",
      "/pricing",
      "/pricing/elite",
      "/legal",
      "/legal/privacy",
      "/login",
      "/reset-password",
      "/verify-email",
      "/manifest.webmanifest",
    ]) {
      expect(isPublicPath(path), path).toBe(true);
    }
  });

  it("keeps app and admin routes protected", () => {
    for (const path of [
      "/dashboard",
      "/account",
      "/admin",
      "/props",
      "/teams",
      "/teams/BOS",
    ]) {
      expect(isPublicPath(path), path).toBe(false);
    }
  });

  it("matches prefixes on path boundaries only", () => {
    expect(isPublicPath("/pricingx")).toBe(false);
    expect(isPublicPath("/login-again")).toBe(false);
    expect(isPublicPath("/legal-notice")).toBe(false);
    expect(APP_HOME).toBe("/dashboard");
  });
});
