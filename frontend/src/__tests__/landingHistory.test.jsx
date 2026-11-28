import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

const mockUseAuth = vi.fn();
vi.mock("../context/AuthContext", async () => {
  const actual = await vi.importActual("../context/AuthContext");
  return {
    ...actual,
    useAuth: () => mockUseAuth(),
  };
});

import LandingPage from "../pages/LandingPage";
import HistoryPage from "../pages/HistoryPage";
import Navbar from "../components/Navbar";
import { LanguageProvider } from "../context/LanguageContext";

function ConsoleGoalSpy() {
  const loc = useLocation();
  return <div data-testid="prefill">{loc.state?.prefillGoal || "none"}</div>;
}

describe("Phase 5 Landing & History Pages", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders exact Akyrux.BoT headline, two connected agents, and 4 prefill workflow cards", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/console" element={<ConsoleGoalSpy />} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByRole("heading", { name: "Akyrux.BoT" })).toBeInTheDocument();
    expect(screen.getByText("RESEARCH AGENT")).toBeInTheDocument();
    expect(screen.getByText("DEVELOPER AGENT")).toBeInTheDocument();

    for (const title of [
      "Market Analysis",
      "Software Development",
      "Content Strategy",
      "Cybersecurity Review",
    ]) {
      expect(screen.getByText(title)).toBeInTheDocument();
    }

    fireEvent.click(screen.getByText("Cybersecurity Review").closest("button"));
    expect(screen.getByTestId("prefill").textContent).toMatch(/cybersecurity/i);
  });

  it("loads saved projects on HistoryPage and links to reopen each", async () => {
    mockUseAuth.mockReturnValue({
      user: { uid: "u1" },
      getIdToken: vi.fn().mockResolvedValue("tok"),
    });
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      headers: { get: () => "application/json" },
      json: async () => ({
        projects: [
          {
            id: "proj-1",
            title: "Tech Fest Site",
            goal: "Build a one-page tech fest site",
            mode: "akyrux",
            status: "running",
            roundCount: 2,
            updatedAt: "2026-11-27T07:00:00Z",
          },
        ],
      }),
    });

    render(
      <MemoryRouter>
        <HistoryPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Tech Fest Site")).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: /Reopen/i })).toHaveAttribute(
      "href",
      "/console/proj-1"
    );

    // Delete with confirmation removes the project from the list
    fireEvent.click(screen.getByRole("button", { name: /^Delete$/i }));
    fireEvent.click(screen.getByRole("button", { name: /^Confirm$/i }));
    await waitFor(() => {
      expect(screen.queryByText("Tech Fest Site")).not.toBeInTheDocument();
    });
  });

  it("switches UI language between English and Kannada (ಕನ್ನಡ)", () => {
    mockUseAuth.mockReturnValue({
      user: null,
      logout: vi.fn(),
    });
    render(
      <LanguageProvider>
        <MemoryRouter>
          <Navbar />
          <LandingPage />
        </MemoryRouter>
      </LanguageProvider>
    );

    expect(screen.getByRole("button", { name: /Launch Agent Console/i })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Language selector/i), {
      target: { value: "kn" },
    });
    expect(screen.getByRole("button", { name: /ಏಜೆಂಟ್ ಕನ್ಸೋಲ್ ಪ್ರಾರಂಭಿಸಿ/i })).toBeInTheDocument();
    expect(screen.getByText(/ಮಾರುಕಟ್ಟೆ ವಿಶ್ಲೇಷಣೆ/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Language selector/i), {
      target: { value: "hi" },
    });
    expect(screen.getByRole("button", { name: /एजेंट कंसोल शुरू करें/i })).toBeInTheDocument();
    expect(screen.getByText(/बाज़ार विश्लेषण/i)).toBeInTheDocument();
  });
});
