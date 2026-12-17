import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "./api";

export function useEngagement() {
  const { eid } = useParams();
  const q = useQuery({ queryKey: ["engagement", eid], queryFn: () => api<any>(`/engagements/${eid}`), enabled: !!eid });
  const steps: Record<number, any> = {};
  (q.data?.steps || []).forEach((s: any) => (steps[s.step_no] = s));
  const locked = q.data?.engagement?.status === "Locked";
  const approved = (n: number) => locked || steps[n]?.status === "Approved";
  return { eid: eid!, q, data: q.data, steps, approved, locked };
}
