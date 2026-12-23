import { compose } from "./compose";

/** Start an empty system, and read the activation code of the administrator from the setup. */
export default function globalSetup() {
  // A stopped run can leave its containers. This project has only test data.
  compose("down", "--volumes");
  try {
    compose("up", "--detach", "--wait", "--wait-timeout", "120", "api", "worker");
  } catch (error) {
    console.error(compose("logs", "--no-color", "--tail", "40"));
    throw error;
  }
  const code = /YON-3001\s+(\S+)/.exec(compose("logs", "--no-log-prefix", "setup"))?.[1];
  if (!code) throw new Error("The setup printed no activation code for YON-3001.");
  process.env.E2E_ADMIN_CODE = code;
}
