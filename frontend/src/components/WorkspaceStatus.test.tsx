import { describe, expect, it } from "vitest";
import type { IntegrationReport } from "@/lib/types";
import { statusNotes } from "./WorkspaceStatus";

const status = { sample_data: true, claude_configured: false, routine_model: "claude-sonnet-5-5",
  hard_model: "claude-opus-5-5", github_configured: false, sandbox_mode: "local" as const };
const report = (over: Partial<IntegrationReport["integrations"]> = {}): IntegrationReport => ({
  checked_at: "2026-12-13T00:00:00Z",
  integrations: {
    database: { state: "verified", detail: "5 migrations applied" },
    claude: { state: "not_configured", detail: "no key" },
    github: { state: "not_configured", detail: "no token" },
    sandbox: { state: "verified", detail: "jail", isolation: "jail" },
    auth: { state: "configured", detail: "dev" },
    ...over,
  },
});
const texts = (r: IntegrationReport, s = status) => statusNotes(s, r).map((n) => n.text).join(" | ");

describe("statusNotes", () => {
  it("labels sample data and says which integrations failed their live check", () => {
    const t = texts(report());
    expect(t).toMatch(/Sample workspace/);
    expect(t).toMatch(/Claude is not connected/);
    expect(t).toMatch(/no pull request is opened/);
    expect(t).not.toMatch(/Patch testing/);
  });

  it("only claims live Claude replies when the check verified the key and models", () => {
    expect(texts(report({ claude: { state: "unavailable", detail: "the API key was rejected (HTTP 401)" } })))
      .toMatch(/Claude is unavailable: the API key was rejected/);
    const live = texts(report({ claude: { state: "verified", detail: "ok" }, github: { state: "verified", detail: "ok" } }),
      { ...status, sample_data: false });
    expect(live).toMatch(/live from Claude \(claude-sonnet-5-5; claude-opus-5-5/);
    expect(live).not.toMatch(/Sample workspace|GitHub/);
  });

  it("reports a runner that cannot isolate patches", () => {
    expect(texts(report({ sandbox: { state: "unavailable", detail: "isolation unavailable" } }))).toMatch(/Patch testing is unavailable/);
  });
});
