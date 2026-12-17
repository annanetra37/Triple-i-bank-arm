import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useEngagement } from "../hooks";
import { ErrorBox, Info } from "../components/ui";

export default function Peers() {
  const { eid, approved } = useEngagement();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["peers", eid], queryFn: () => api(`/engagements/${eid}/peers`) });
  const [reason, setReason] = useState<Record<string, string>>({});
  const [show, setShow] = useState<string | null>(null);
  const inv = () => { qc.invalidateQueries({ queryKey: ["peers", eid] }); qc.invalidateQueries({ queryKey: ["topics", eid] }); };
  const add = useMutation({ mutationFn: (pid: string) => api(`/engagements/${eid}/peers`, { body: { peer_id: pid, reason: reason[pid] || "" } }), onSuccess: inv });
  const del = useMutation({ mutationFn: (pid: string) => api(`/engagements/${eid}/peers/${pid}`, { method: "DELETE" }), onSuccess: inv });
  const peers: any[] = q.data?.peers || [];
  const n = peers.filter((p) => p.selected).length;
  const ro = approved(6);
  return (
    <>
      <h1>Peer selection (Layer 3) <Info term="layer3" /></h1>
      <p className="muted">Choose 4–6 peers from the peer library, with a reason for each. Peer scores (0/1/2 with citation and page) are maintained once in the library and reused.</p>
      {n < 4 && <div className="alert warn">{n} peers selected. Select at least 4.</div>}
      <ErrorBox error={add.error || del.error} />
      <table>
        <thead><tr><th>Peer</th><th>Report</th><th>Year</th><th>Selected</th><th>Reason</th><th /></tr></thead>
        <tbody>
          {peers.map((p) => (
            <tr key={p.id}>
              <td><button className="link" onClick={() => setShow(show === p.id ? null : p.id)}>{p.name}</button></td>
              <td className="small">{p.report_title}</td><td>{p.report_year}</td><td>{p.selected ? "✓" : ""}</td>
              <td>{p.selected ? p.selection_reason : <input disabled={ro} placeholder="Why this peer fits" value={reason[p.id] || ""} onChange={(e) => setReason({ ...reason, [p.id]: e.target.value })} />}</td>
              <td>{p.selected ? <button disabled={ro} onClick={() => del.mutate(p.id)}>Remove</button> : <button disabled={ro || !reason[p.id]} className="primary" onClick={() => add.mutate(p.id)}>Select</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {show && (
        <>
          <h2>Peer evidence: {peers.find((p) => p.id === show)?.name}</h2>
          <div className="tablewrap"><table><thead><tr><th>Topic</th><th className="num">Score</th><th>Quote / citation</th><th>Page</th></tr></thead>
            <tbody>{(q.data?.scores || []).filter((s: any) => s.peer_id === show).sort((a: any, b: any) => a.topic_code.localeCompare(b.topic_code)).map((s: any) => (
              <tr key={s.id}><td>{s.topic_code}</td><td className="num">{s.score}</td><td className="small">{s.citation || "–"}</td><td>{s.page || "–"}</td></tr>
            ))}</tbody></table></div>
        </>
      )}
    </>
  );
}
