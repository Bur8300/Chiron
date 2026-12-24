/// <reference types="node" />
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, expect, test } from "vitest";
import { coverIosScreen } from "../../frontend/src/mobile/platform";

const page = readFileSync("index.html", "utf8");
const viewport = () =>
  document.querySelector<HTMLMetaElement>("meta[name=viewport]")!.content;

beforeEach(() => {
  document.head.innerHTML = /<meta name="viewport"[^>]*>/.exec(page)![0];
});
afterEach(() => {
  document.head.innerHTML = "";
});

test("the iOS application uses the full screen, so the safe area has a size", () => {
  coverIosScreen("ios");
  coverIosScreen("ios");
  expect(viewport()).toBe(
    "width=device-width, initial-scale=1.0, viewport-fit=cover",
  );
});

// Capacitor on Android reads the tag. With "cover" it stops moving the page below the status bar.
test.each(["android", "web"] as const)("%s keeps the viewport of index.html", (platform) => {
  coverIosScreen(platform);
  expect(viewport()).toBe("width=device-width, initial-scale=1.0");
});
