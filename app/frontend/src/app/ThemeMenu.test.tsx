import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { ThemeMenu } from "./ThemeMenu";

function openMenu(triggerName: string) {
  return screen.getByRole("button", { name: triggerName });
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-motion");
});

afterEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-motion");
});

describe("ThemeMenu", () => {
  it("defaults to following the system theme with full motion", () => {
    render(<ThemeMenu />);
    expect(
      screen.getByRole("button", { name: "主题：跟随系统；动画正常" }),
    ).toBeInTheDocument();
    // jsdom 系统偏好为浅色、无减弱动效：生效主题随系统为浅色，动效完整无角标。
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(document.documentElement.dataset.motion).toBe("full");
    expect(document.querySelector("[data-motion-badge]")).toBeNull();
  });

  it("selects dark from the menu, applies it document-wide and persists it", async () => {
    render(<ThemeMenu />);
    fireEvent.pointerDown(openMenu("主题：跟随系统；动画正常"), {
      button: 0,
      ctrlKey: false,
    });
    fireEvent.click(await screen.findByRole("menuitem", { name: /深色/ }));

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem("ecom.theme.v1")).toBe("dark");
    expect(
      screen.getByRole("button", { name: "主题：深色；动画正常" }),
    ).toBeInTheDocument();
  });

  it("selects motion off from the menu and badges the trigger", async () => {
    render(<ThemeMenu />);
    fireEvent.pointerDown(openMenu("主题：跟随系统；动画正常"), {
      button: 0,
      ctrlKey: false,
    });
    fireEvent.click(await screen.findByRole("menuitem", { name: /关闭动画/ }));

    expect(document.documentElement.dataset.motion).toBe("off");
    expect(localStorage.getItem("ecom.motion.v1")).toBe("off");
    expect(document.querySelector('[data-motion-badge="off"]')).not.toBeNull();
    expect(screen.getByRole("button", { name: /动画关闭/ })).toBeInTheDocument();
  });

  it("badges reduced motion when the system prefers reduced motion", () => {
    const original = window.matchMedia;
    window.matchMedia = ((query: string) =>
      ({
        matches: query.includes("prefers-reduced-motion"),
        media: query,
        onchange: null,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
        addListener: () => undefined,
        removeListener: () => undefined,
        dispatchEvent: () => false,
      }) as MediaQueryList) as typeof window.matchMedia;

    try {
      render(<ThemeMenu />);
      expect(document.documentElement.dataset.motion).toBe("reduced");
      expect(document.querySelector('[data-motion-badge="reduced"]')).not.toBeNull();
      expect(screen.getByRole("button", { name: /动画减弱/ })).toBeInTheDocument();
    } finally {
      window.matchMedia = original;
    }
  });
});
