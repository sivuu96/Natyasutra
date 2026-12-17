import { render, screen } from "@testing-library/react";
import { SiteHeader } from "@/components/layout/SiteHeader";

vi.mock("next/navigation", () => ({ usePathname: () => "/gurus/1-leela-samson" }));

describe("SiteHeader", () => {
  it("marks the section the visitor is in, in both menus", () => {
    render(<SiteHeader />);
    const gurus = screen.getAllByRole("link", { name: "Gurus" });
    expect(gurus).toHaveLength(2);
    for (const link of gurus) expect(link).toHaveAttribute("aria-current", "page");
    for (const link of screen.getAllByRole("link", { name: "Music" })) expect(link).not.toHaveAttribute("aria-current");
  });
});
