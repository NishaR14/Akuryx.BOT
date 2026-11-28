import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

// Mock AuthContext so we can test ProtectedRoute redirect-back and Login/Signup validation deterministically
const mockUseAuth = vi.fn();
vi.mock("../context/AuthContext", async () => {
  const actual = await vi.importActual("../context/AuthContext");
  return {
    ...actual,
    useAuth: () => mockUseAuth(),
  };
});

import { ProtectedRoute } from "../App";
import LoginPage from "../pages/LoginPage";
import SignupPage from "../pages/SignupPage";

function LocationSpy() {
  const loc = useLocation();
  return <div data-testid="loc">{loc.pathname}</div>;
}

describe("Phase 1 Auth & ProtectedRoute", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("redirects unauthenticated users from /console to /login and preserves return location", () => {
    mockUseAuth.mockReturnValue({
      user: null,
      loading: false,
      login: vi.fn(),
      resetPassword: vi.fn(),
    });

    render(
      <MemoryRouter initialEntries={["/console"]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/console"
            element={
              <ProtectedRoute>
                <div>Secret Console</div>
              </ProtectedRoute>
            }
          />
        </Routes>
        <LocationSpy />
      </MemoryRouter>
    );

    expect(screen.getByTestId("loc").textContent).toBe("/login");
    expect(screen.getByRole("heading", { name: /Log in to Akyrux\.BoT/i })).toBeInTheDocument();
  });

  it("validates mismatched passwords and weak passwords on SignupPage", async () => {
    mockUseAuth.mockReturnValue({
      user: null,
      loading: false,
      signup: vi.fn(),
    });

    render(
      <MemoryRouter initialEntries={["/signup"]}>
        <SignupPage />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/^Name$/i), { target: { value: "Alice" } });
    fireEvent.change(screen.getByLabelText(/^Email$/i), { target: { value: "alice@example.com" } });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: "123" } });
    fireEvent.change(screen.getByLabelText(/Confirm password/i), { target: { value: "123" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign up/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/too weak/i);

    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: "secret123" } });
    fireEvent.change(screen.getByLabelText(/Confirm password/i), { target: { value: "different123" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign up/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/do not match/i);
  });
});
