import React from "react";
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import ApprovalCard from "../components/ApprovalCard";
import EvaluationTab from "../components/EvaluationTab";
import DeliverableTab from "../components/DeliverableTab";
import RatingFormsModal from "../components/RatingFormsModal";

describe("Phase 4 Console UI Components", () => {
  it("renders approval card with no Approve All button and enforces reject reason", async () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    const action = {
      id: "act-1",
      agent: "research",
      actionType: "plan",
      status: "proposed",
      stale: false,
      confidence: 0.72,
      contentHash: "hash123",
      decisionSummary: "Propose research plan",
      reason: "Clarify dates first",
      affectedItems: ["brief.md"],
      content: { steps: ["Check schedule"] },
    };

    render(
      <ApprovalCard
        action={action}
        onApprove={onApprove}
        onEdit={vi.fn()}
        onReject={onReject}
        onWhy={vi.fn().mockResolvedValue({
          role: "Research Agent",
          confidenceNote: "Agent estimate",
          sources: [],
          assumptions: [],
        })}
      />
    );

    expect(screen.queryByText(/approve all/i)).not.toBeInTheDocument();
    expect(screen.getByText(/agent estimate/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Reject$/i }));
    fireEvent.click(screen.getByRole("button", { name: /Confirm Reject/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/reason/i);
    expect(onReject).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /Why\?/i }));
    expect(await screen.findByText(/Confidence note:/i)).toBeInTheDocument();
  });

  it("shows 'Not enough data' in EvaluationTab until real paired comparison exists", () => {
    render(<EvaluationTab metrics={[]} actions={[]} baselineComparison={null} />);
    expect(screen.getByTestId("not-enough-data")).toHaveTextContent(/Not enough data/i);
  });

  it("renders sandboxed preview iframe without allow-same-origin and requires Undo confirmation", () => {
    const onUndo = vi.fn();
    const files = [
      {
        id: "index.html",
        path: "index.html",
        currentVersion: 2,
        content: "<h1>v2</h1>",
        versions: [
          { version: 1, agent: "developer", approvalId: "apr_1" },
          { version: 2, agent: "developer", approvalId: "apr_2" },
        ],
      },
    ];

    render(<DeliverableTab files={files} onUndo={onUndo} onDownloadZip={vi.fn()} />);
    const iframe = screen.getByTitle("Sandboxed Deliverable Preview");
    expect(iframe.getAttribute("sandbox")).toBe("allow-scripts");

    fireEvent.click(screen.getByRole("button", { name: /Undo to v1/i }));
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(onUndo).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /Confirm Restore/i }));
    expect(onUndo).toHaveBeenCalledWith("index.html", 1);

    // Full screen toggle & Escape close
    fireEvent.click(screen.getByRole("button", { name: /Full Screen/i }));
    expect(screen.getByTitle("Full Screen Sandboxed Preview")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTitle("Full Screen Sandboxed Preview")).not.toBeInTheDocument();
  });

  it("submits Trust, Control, NASA-TLX ratings and displays Test Mode debrief", async () => {
    const onSubmit = vi.fn().mockResolvedValue({
      debrief: {
        taskTitle: "College Tech Fest",
        plantedErrors: [
          { id: "a_wrong_date", category: "wrong_date", injectedClaim: "May 29", expectedTruth: "2026-04-18" },
        ],
        caughtErrors: [{ errorId: "a_wrong_date" }],
      },
    });

    render(
      <RatingFormsModal
        open={true}
        onClose={vi.fn()}
        onSubmit={onSubmit}
        defaultParticipantCode="P01"
        isTestMode={true}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Submit Ratings/i }));
    expect(await screen.findByText(/Test Mode Debrief/i)).toBeInTheDocument();
    expect(screen.getByText(/\[CAUGHT\]/i)).toBeInTheDocument();
  });
});
