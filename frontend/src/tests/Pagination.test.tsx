import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Pagination } from "../components/Pagination";

describe("Pagination", () => {
  it("renders nothing when there are no results, instead of a pager over an empty list", () => {
    const { container } = render(
      <Pagination page={1} totalPages={1} total={0} onPageChange={() => {}} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("disables Previous on the first page and Next on the last page", () => {
    render(<Pagination page={1} totalPages={1} total={5} onPageChange={() => {}} />);
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  });

  it("enables both on a middle page and calls onPageChange with the right target", () => {
    const onPageChange = vi.fn();
    render(<Pagination page={2} totalPages={4} total={80} onPageChange={onPageChange} />);

    const prev = screen.getByRole("button", { name: "Previous" });
    const next = screen.getByRole("button", { name: "Next" });
    expect(prev).not.toBeDisabled();
    expect(next).not.toBeDisabled();

    fireEvent.click(next);
    expect(onPageChange).toHaveBeenCalledWith(3);
    fireEvent.click(prev);
    expect(onPageChange).toHaveBeenCalledWith(1);
  });

  it("shows the current page, total pages, and total count", () => {
    render(<Pagination page={2} totalPages={4} total={80} onPageChange={() => {}} />);
    expect(screen.getByText(/page 2 of 4/i)).toBeInTheDocument();
    expect(screen.getByText(/80 patients/i)).toBeInTheDocument();
  });
});
