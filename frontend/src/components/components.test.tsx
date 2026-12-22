import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../state/auth";
import type { Role } from "../types/api";
import { Money } from "./Money";
import { ReleaseForm } from "./ReleaseForm";
import { StatusBadge } from "./StatusBadge";

function withRole(role: Role | null, ui: React.ReactNode) {
  return render(<AuthProvider initialUser={role ? { username: "u", role } : null}>{ui}</AuthProvider>);
}

describe("StatusBadge", () => {
  it.each([
    ["AWAITING", "Awaiting"],
    ["PROVISIONAL", "Provisional"],
    ["FINAL", "Final"],
    ["QUARANTINED", "Quarantined"],
  ] as const)("pairs colour with an inline SVG icon and text for %s", (status, text) => {
    render(<StatusBadge status={status} />);
    const el = screen.getByText(new RegExp(text));
    expect(el.querySelector("svg")).not.toBeNull();
    expect(el).toHaveAttribute("data-status", status);
    expect(el).toHaveClass(`chip-${status.toLowerCase()}`);
  });
});

describe("Money", () => {
  it("shows the API string unchanged and a dash for null", () => {
    const { rerender } = render(<Money value="₹4,52,300.00" paise={45230000} />);
    expect(screen.getByText("₹4,52,300.00")).toBeInTheDocument();
    rerender(<Money value={null} />);
    expect(screen.getByText("-")).toBeInTheDocument();
  });
});

describe("ReleaseForm", () => {
  it("is hidden from viewers", () => {
    withRole("viewer", <ReleaseForm actions={["OVERRIDE_PUBLISH"]} onSubmit={vi.fn()} />);
    expect(screen.queryByRole("form", { name: /release/i })).toBeNull();
    expect(screen.getByText(/requires the approver role/i)).toBeInTheDocument();
  });

  it("rejects notes shorter than 20 characters and submits valid ones", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();
    withRole("approver", <ReleaseForm actions={["ACCEPT_INCOMING", "OVERRIDE_PUBLISH"]} onSubmit={onSubmit} />);
    await user.selectOptions(screen.getByLabelText("Action"), "OVERRIDE_PUBLISH");
    await user.type(screen.getByLabelText(/Note/), "too short");
    await user.click(screen.getByRole("button", { name: /release store-day/i }));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(/at least 20/);

    await user.clear(screen.getByLabelText(/Note/));
    await user.type(screen.getByLabelText(/Note/), "Verified against till slips by finance");
    await user.click(screen.getByRole("button", { name: /release store-day/i }));
    expect(onSubmit).toHaveBeenCalledWith("OVERRIDE_PUBLISH", "Verified against till slips by finance");
    expect(await screen.findByRole("status")).toHaveTextContent(/Release requested/);
  });

  it("counts whitespace-only padding as missing characters", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    withRole("admin", <ReleaseForm actions={["KEEP_EXISTING"]} onSubmit={onSubmit} />);
    await user.selectOptions(screen.getByLabelText("Action"), "KEEP_EXISTING");
    await user.type(screen.getByLabelText(/Note/), "ok" + " ".repeat(30));
    await user.click(screen.getByRole("button", { name: /release store-day/i }));
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
