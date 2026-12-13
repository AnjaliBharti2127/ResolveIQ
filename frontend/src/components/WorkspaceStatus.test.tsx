import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { WorkspaceStatus } from "./WorkspaceStatus";

const base = { sample_data: true, claude_configured: false, routine_model: "claude-sonnet-5-5",
  hard_model: "claude-opus-5-5", github_configured: false, sandbox_mode: "local" as const };

describe("WorkspaceStatus", () => {
  it("labels sample data and says which integrations are missing", () => {
    render(<WorkspaceStatus status={base} />);
    expect(screen.getByText(/Sample workspace/)).toBeInTheDocument();
    expect(screen.getByText(/Claude is not connected/)).toBeInTheDocument();
    expect(screen.getByText(/no pull request is opened/)).toBeInTheDocument();
  });

  it("names the models when Claude is live and omits the sample note for real workspaces", () => {
    render(<WorkspaceStatus status={{ ...base, sample_data: false, claude_configured: true, github_configured: true }} />);
    expect(screen.queryByText(/Sample workspace/)).toBeNull();
    expect(screen.getByText(/live from Claude \(claude-sonnet-5-5; claude-opus-5-5/)).toBeInTheDocument();
    expect(screen.queryByText(/GitHub is not connected/)).toBeNull();
  });
});
