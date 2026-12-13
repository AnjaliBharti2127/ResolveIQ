import type { WorkspaceStatus as Status } from "@/lib/types";
import { cn } from "@/lib/utils";

/** One line under the header so sample data and missing integrations are never mistaken for live results. */
export function WorkspaceStatus({ status }: { status: Status | undefined }) {
  if (!status) return null;
  const notes: { text: string; warn?: boolean }[] = [];
  if (status.sample_data) notes.push({ text: "Sample workspace: the people, business rules and CollectionOps app are seeded test data." });
  notes.push(
    status.claude_configured
      ? { text: `Agent replies come live from Claude (${status.routine_model}; ${status.hard_model} after a failed fix or reopen).` }
      : { text: "Claude is not connected, so agent runs stop with an error until an API key is set.", warn: true },
  );
  if (!status.github_configured) notes.push({ text: "GitHub is not connected: approved fixes stay as reviewed diffs and no pull request is opened.", warn: true });
  if (status.sandbox_mode === "disabled") notes.push({ text: "Patch testing is switched off on this server.", warn: true });
  return (
    <div role="status" aria-label="Workspace status" className="border-b border-line bg-raised/60 px-4 py-1.5 sm:px-6 lg:px-8">
      <ul className="mx-auto flex max-w-[1400px] flex-wrap gap-x-5 gap-y-0.5 text-2xs leading-relaxed text-muted">
        {notes.map((n) => (
          <li key={n.text} className={cn(n.warn && "text-amber")}>{n.text}</li>
        ))}
      </ul>
    </div>
  );
}
