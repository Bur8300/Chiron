import type { ReactNode } from "react";
import type { MobileRuntime } from "../mobile/runtime";
import { AuthContext } from "./auth-context";
import { useSession } from "./useSession";
export function AuthProvider({
  children,
  fetch,
  mobile,
}: {
  children: ReactNode;
  fetch?: (request: Request) => Promise<Response>;
  mobile?: MobileRuntime;
}) {
  const value = useSession(fetch, mobile);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
