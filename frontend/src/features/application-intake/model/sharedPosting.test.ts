import { describe, expect, it } from "vitest";

import { sharedPosting } from "./sharedPosting";

const share = (params: Record<string, string>) => sharedPosting(`?${new URLSearchParams(params).toString()}`);

describe("sharedPosting", () => {
  it("is nothing when the address carries no share", () => {
    expect(sharedPosting("")).toBeNull();
    expect(sharedPosting("?tab=all")).toBeNull();
  });

  it("takes a browser's shared url", () => {
    expect(share({ title: "Backend Engineer", url: "https://jobs.example/42" })).toEqual({
      url: "https://jobs.example/42",
      text: null,
    });
  });

  it("finds LinkedIn's link inside the shared text and drops the sentence's punctuation", () => {
    expect(share({ text: "Check out this job at Acme: https://www.linkedin.com/jobs/view/4498146916." })).toEqual({
      url: "https://www.linkedin.com/jobs/view/4498146916",
      text: null,
    });
    expect(share({ text: "(https://jobs.example/1)" })).toEqual({ url: "https://jobs.example/1", text: null });
  });

  it("keeps a query string that is part of the link", () => {
    expect(share({ text: "https://www.linkedin.com/jobs/search/?currentJobId=4437000878&x=1" })?.url).toBe(
      "https://www.linkedin.com/jobs/search/?currentJobId=4437000878&x=1",
    );
  });

  it("prefers the url over a link quoted in the text", () => {
    expect(share({ text: "see https://other.example", url: "https://jobs.example/1" })?.url).toBe(
      "https://jobs.example/1",
    );
  });

  it("treats a long shared text without a link as the posting itself", () => {
    const posting = "דרוש/ה מפתח/ת Python עם ניסיון של שלוש שנים לפחות בעבודה עם מערכות נתונים גדולות ובסיסי נתונים";
    expect(share({ text: posting })).toEqual({ url: null, text: posting });
  });

  it("reports a share it cannot use", () => {
    expect(share({ title: "Acme", text: "look at this" })).toEqual({ url: null, text: null });
    expect(share({ url: "javascript:alert(1)" })).toEqual({ url: null, text: null });
  });
});
