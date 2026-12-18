import type { ReactNode } from "react";
import { AuthContext } from "./auth-context";
import { useSession } from "./useSession";
export function AuthProvider({
  children,
  fetch,
}: {
  children: ReactNode;
  fetch?: (request: Request) => Promise<Response>;
}) {
  const value = useSession(fetch);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
