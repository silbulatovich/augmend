import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LoginPage } from "../components/LoginPage";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("LoginPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("submits username and password and calls onLoggedIn with the parsed clinician", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ id: "clin_1", username: "amara", name: "Dr. Amara Chen" }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const onLoggedIn = vi.fn();

    render(<LoginPage onLoggedIn={onLoggedIn} />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "amara" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Password123!" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() =>
      expect(onLoggedIn).toHaveBeenCalledWith({ id: "clin_1", username: "amara", name: "Dr. Amara Chen" }),
    );

    const [, init] = fetchMock.mock.calls[0];
    expect(JSON.parse((init as RequestInit).body as string)).toEqual({
      username: "amara",
      password: "Password123!",
    });
  });

  it("surfaces a failed login instead of failing silently, and never calls onLoggedIn", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ error: { code: "401", message: "Invalid username or password" } }, 401),
      ),
    );
    const onLoggedIn = vi.fn();

    render(<LoginPage onLoggedIn={onLoggedIn} />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "amara" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/invalid username or password/i));
    expect(onLoggedIn).not.toHaveBeenCalled();
  });
});
