import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, type ReactNode } from "react";
import { get, type Schemas } from "../api/client";

export type Me = Schemas["UserOut"];
export type SetupStatus = Schemas["SetupStatus"];

interface SessionValue {
  me: Me;
  status: SetupStatus;
  can: (...roles: string[]) => boolean;
  isStaff: boolean;
}

const Ctx = createContext<SessionValue | null>(null);

export function useSetupStatus() {
  return useQuery({ queryKey: ["setup-status"], queryFn: () => get<SetupStatus>("/setup/status"), staleTime: 60_000 });
}

export function useMeQuery() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => (await get<{ user: Me | null }>("/auth/session")).user,
    staleTime: 60_000,
    retry: false,
  });
}

export function SessionProvider({ me, status, children }: { me: Me; status: SetupStatus; children: ReactNode }) {
  const can = (...roles: string[]) => me.roles.includes("admin") || roles.some((r) => me.roles.includes(r));
  return (
    <Ctx.Provider value={{ me, status, can, isStaff: can("agent", "approver", "auditor") }}>{children}</Ctx.Provider>
  );
}

export function useSession(): SessionValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSession outside SessionProvider");
  return v;
}

export function useRefreshSession() {
  const qc = useQueryClient();
  return () => Promise.all([qc.invalidateQueries({ queryKey: ["me"] }), qc.invalidateQueries({ queryKey: ["setup-status"] })]);
}
