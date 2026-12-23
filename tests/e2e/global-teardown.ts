import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { compose } from "./compose";

/** Keep the logs of the containers for a failed run, and remove the system. */
export default function globalTeardown() {
  const folder = join(__dirname, "results");
  mkdirSync(folder, { recursive: true });
  // Without the setup: its log has activation codes.
  const logs = compose("logs", "--no-color", "api", "worker", "evren");
  writeFileSync(join(folder, "containers.log"), logs);
  compose("down", "--volumes");
}
