import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi, beforeEach } from "vitest";

import App from "./App";
import { api } from "@/api/client";
import * as apiLib from "@/lib/api";

vi.mock("@/api/client", () => ({
  api: { POST: vi.fn() },
}));

describe("App", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
  });

  it("renders a screen inside the app shell and shows its menu", () => {
    render(
      <MemoryRouter initialEntries={["/notes"]}>
        <App />
      </MemoryRouter>,
    );
    // getAllByText, not getByText: the page may repeat its menu item's text.
    expect(screen.getAllByText("My notes").length).toBeGreaterThan(0);
  });

  it("[AC-007] signing out revokes the session, clears it locally and lands on Sign in with the signed-out message", async () => {
    (api.POST as ReturnType<typeof vi.fn>).mockResolvedValue({
      data: undefined,
      response: { status: 204 },
    });
    const clearSessionTokenSpy = vi.spyOn(apiLib, "clearSessionToken");

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/notes"]}>
        <App />
      </MemoryRouter>,
    );

    await user.click(screen.getByTestId("sign-out-btn"));

    await waitFor(() => expect(api.POST).toHaveBeenCalledWith("/auth/logout", {}));
    await waitFor(() => expect(clearSessionTokenSpy).toHaveBeenCalled());
    expect(await screen.findByTestId("sign-in-to-notes-title")).toBeInTheDocument();
    expect(screen.getByText("You have been signed out")).toBeInTheDocument();
  });
});
