import { execFileSync } from "node:child_process";
import { join } from "node:path";

/** Run `docker compose` on the system of the end-to-end tests. */
export function compose(...args: string[]) {
  return execFileSync("docker", ["compose", "--progress", "quiet", "-f", join(__dirname, "docker-compose.yml"), ...args], {
    encoding: "utf8",
    stdio: ["ignore", "pipe", "inherit"],
    maxBuffer: 50_000_000,
  });
}
