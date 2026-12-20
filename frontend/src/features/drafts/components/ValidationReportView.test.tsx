import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ValidationReportView } from "./ValidationReportView";

describe("ValidationReportView", () => {
  it("uses Hebrew copy for a known issue code and hides raw validation prose", () => {
    render(
      <ValidationReportView
        report={{
          passed: false,
          groups: { content: false },
          evidence: {},
          issues: [
            {
              group: "content",
              code: "unsupported-derived-claim",
              hard: true,
              message: "extractive derived wording must link exactly one canonical fact",
            },
          ],
        }}
      />,
    );

    expect(screen.getByText("הניסוח שנגזר אינו נתמך באופן מלא בעובדה המקושרת.")).toBeInTheDocument();
    expect(screen.queryByText(/extractive derived wording/)).not.toBeInTheDocument();
  });

  it("names a warning in Hebrew and quotes the line it is about, without the claim id", () => {
    render(
      <ValidationReportView
        report={{
          passed: true,
          groups: { content: true },
          evidence: {},
          issues: [
            {
              group: "content",
              code: "long-bullet",
              hard: false,
              message:
                "claim b4e15e23-8365 ('Contributed to Node.js and NestJS webhook integrations') is over 35 words",
            },
          ],
        }}
      />,
    );

    expect(screen.getByText("השורה ארוכה מ-35 מילים.")).toBeInTheDocument();
    expect(screen.getByText("Contributed to Node.js and NestJS webhook integrations")).toBeInTheDocument();
    expect(screen.queryByText(/b4e15e23/)).not.toBeInTheDocument();
  });

  it("keeps safe detail for an issue code the client does not know", () => {
    render(
      <ValidationReportView
        report={{
          passed: false,
          groups: { future: false },
          evidence: {},
          issues: [{ group: "future", code: "future-check", hard: true, message: "Safe future explanation." }],
        }}
      />,
    );

    expect(screen.getByText("Safe future explanation.")).toBeInTheDocument();
  });
});
