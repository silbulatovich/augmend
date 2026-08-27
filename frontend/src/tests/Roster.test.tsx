import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Roster } from "../components/Roster";
import type { Patient } from "../api/schemas";

const patients: Patient[] = [
  {
    id: "p1",
    name: "Alex Rivera",
    sessionId: "s1",
    sessionStatus: "in_progress",
    reportId: "r1",
    reportStatus: "draft",
  },
  {
    id: "p2",
    name: "Jordan Lee",
    sessionId: "s2",
    sessionStatus: "finished",
    reportId: "r2",
    reportStatus: "signed",
  },
];

describe("Roster", () => {
  it("renders every patient with their id, session id, and status labels", () => {
    render(<Roster patients={patients} selectedPatientId={null} onSelect={() => {}} />);
    expect(screen.getByText("Alex Rivera")).toBeInTheDocument();
    expect(screen.getByText("In progress")).toBeInTheDocument();
    expect(screen.getByText(/p1 · s1/)).toBeInTheDocument();
    expect(screen.getByText("Jordan Lee")).toBeInTheDocument();
    expect(screen.getByText("Finished")).toBeInTheDocument();
  });

  it("shows the report status alongside the session status", () => {
    render(<Roster patients={patients} selectedPatientId={null} onSelect={() => {}} />);
    expect(screen.getByText("Draft")).toBeInTheDocument();
    expect(screen.getByText("Signed")).toBeInTheDocument();
  });

  it("calls onSelect with the clicked patient", () => {
    const onSelect = vi.fn();
    render(<Roster patients={patients} selectedPatientId={null} onSelect={onSelect} />);
    fireEvent.click(screen.getByText("Jordan Lee"));
    expect(onSelect).toHaveBeenCalledWith(patients[1]);
  });

  it("shows a distinct empty state instead of an empty list with no explanation", () => {
    render(<Roster patients={[]} selectedPatientId={null} onSelect={() => {}} />);
    expect(screen.getByText(/no patients assigned/i)).toBeInTheDocument();
  });

  it("never renders a patient that isn't in the props it was given", () => {
    render(<Roster patients={[patients[0]]} selectedPatientId={null} onSelect={() => {}} />);
    expect(screen.queryByText("Jordan Lee")).not.toBeInTheDocument();
  });
});
