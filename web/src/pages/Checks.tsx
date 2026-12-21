import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useAuth } from "../auth";
import { useEngagement } from "../hooks";
import { Badge, ErrorBox, Modal, Info } from "../components/ui";

const WHERE: Record<string, string> = {
  scoring_row: "scoring", topic_assessment: "topics", candidate: "grouping", loan_dataset: "loanbook", run: "results", library_version: "",
};

export default function Checks() {
  const { eid } = useEngagement();
  const { has } = useAuth();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["checks", eid], queryFn: () => api<any[]>(`/engagements/${eid}/checks`) });
  const [acc, setAcc] = useState<any>(null);
  const [reason, setReason] = useState("");
  const accept = useMutation({
    mutationFn: () => api(`/engagements/${eid}/accepted-warnings`, { body: { code: acc.code, object_id: acc.object_id, reason } }),
    onSuccess: () => { setAcc(null); setReason(""); qc.invalidateQueries({ queryKey: ["checks", eid] }); },
  });
  const issues = q.data || [];
  const errs = issues.filter((i) => i.severity === "error");
  return (
    <>
      <div className="topbar">
        <div><h1>Quality checks <Info term="checks" /></h1><p className="muted">Errors block client exports. A lead reviewer can accept a warning with a reason; it stays recorded.</p></div>
        <button className="primary" onClick={() => q.refetch()}>Run checks</button>
      </div>
      <ErrorBox error={q.error} />
      {q.data && (errs.length ? <div className="alert err">{errs.length} errors: export is blocked until they are fixed.</div> : <div className="alert ok">No errors. Export is allowed.</div>)}
      <table>
        <thead><tr><th>Code</th><th>Severity</th><th>Message</th><th>Record</th><th /></tr></thead>
        <tbody>
          {issues.map((i, k) => (
            <tr key={k}>
              <td>{i.code}</td><td><Badge v={i.severity} />{i.accepted && <span className="badge" style={{ marginLeft: 4 }} title={i.accepted_reason}>accepted</span>}</td>
              <td>{i.message}</td>
              <td>{i.object_type && WHERE[i.object_type] !== undefined ? <Link to={`/e/${eid}/${WHERE[i.object_type]}`}>{i.object_code || i.object_type}</Link> : i.object_code || "–"}</td>
              <td>{i.severity === "warning" && !i.accepted && has("lead_reviewer") && <button className="link" onClick={() => setAcc(i)}>Accept with reason</button>}</td>
            </tr>
          ))}
          {q.data && issues.length === 0 && <tr><td colSpan={5} className="muted">All checks pass.</td></tr>}
        </tbody>
      </table>
      <details style={{ marginTop: 18 }}><summary className="muted">What each check means</summary>
        <ul className="small">
          <li>Q01 digits typed next to score words in narrative text (use placeholders); unknown placeholders are a warning</li><li>Q02 weight sets don't sum to 100%</li>
          <li>Q03 topic journey totals don't equal the universe</li><li>Q04 lead topic in no candidate, or a candidate with no lead</li>
          <li>Q05 opportunity row without source topic</li><li>Q06 signal above 0 without citation</li><li>Q07 critical rule without reason</li><li>Q08 a client workbook shows a rating that differs from its run</li>
          <li>Q09 loan book not reconciled without explanation</li><li>Q10 unclassified NACE share above 5%</li><li>Q11 citation to an archived document</li>
          <li>Q12 funding source allocated to more than one opportunity row</li><li>Q13 provisional row without open item or reason</li><li>Q14 a link points to a topic or request not in this engagement</li><li>Q15 Medium row without a workshop decision (an error once Validated)</li><li>Q16 a step was reopened after approval and not approved again</li><li>Q17 latest run older than the latest input change</li>
        </ul></details>
      {acc && <Modal title={`Accept warning ${acc.code}`} onClose={() => setAcc(null)}>
        <p>{acc.message}</p><ErrorBox error={accept.error} />
        <div className="field"><label>Reason</label><textarea value={reason} onChange={(e) => setReason(e.target.value)} /></div>
        <button className="primary" disabled={!reason.trim()} onClick={() => accept.mutate()}>Accept</button>
      </Modal>}
    </>
  );
}
