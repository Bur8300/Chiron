import { createContext, useContext } from "react";
import type { useSession } from "./useSession";
export const AuthContext = createContext<ReturnType<typeof useSession> | null>(
  null,
);
export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("AuthProvider is required");
  return value;
}
