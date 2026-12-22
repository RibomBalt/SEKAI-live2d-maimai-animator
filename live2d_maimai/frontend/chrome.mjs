import { chromium } from "playwright-core";
import fs from "node:fs";
import os from "node:os";

export async function launch() {
  const executablePath =
    process.env.CHROME ||
    [
      ...fs.globSync(os.homedir() + "/.agent-browser/browsers/*/chrome"),
      "/usr/bin/chromium",
      "/usr/bin/google-chrome",
    ].find((file) => fs.existsSync(file));
  if (!executablePath) throw Error("Set CHROME to the Chrome executable");
  return chromium.launch({
    executablePath,
    args: ["--enable-unsafe-swiftshader"],
  });
}
