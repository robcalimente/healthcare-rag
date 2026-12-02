export default function TracePanel({ trace }) {
  if (!trace) {
    return <div className="trace-panel trace-empty"><div className="trace-title">Retrieval trace</div><p className="trace-hint">Ask a question to inspect its query, evidence, and cited records.</p></div>;
  }
  const labels = { structured: "Structured query", vector: "Vector RAG", abstain: "Clarification needed" };
  return (
    <div className="trace-panel">
      <div className="trace-title">Retrieval trace</div>
      <div className="trace-row"><span className="trace-label">Router path</span><span className={`trace-badge trace-badge-${trace.router_path}`}>{labels[trace.router_path]}</span></div>
      <div className="trace-reason">{trace.router_reason}</div>
      <p className="trace-scope">Reference date: {trace.as_of || "not available"}. {trace.scope}</p>
      {trace.citation_status === "valid_ids_only" && <p className="trace-scope">Citation IDs were validated against the supplied evidence. Whether each source supports its claim still requires review.</p>}
      {trace.warnings?.map((warning) => <p className="chat-error" key={warning}>{warning}</p>)}
      {trace.sql && <div className="trace-sql"><div className="trace-label">Executed query and bound parameters</div><pre>{trace.sql}{"\n\n"}{JSON.stringify(trace.sql_params || [])}</pre></div>}
      {trace.retrieved?.length > 0 && (
        <div className="trace-chunks">
          <div className="trace-label">Evidence ({trace.retrieved.length}) · Cited ({trace.cited_ids?.length || 0})</div>
          {trace.retrieved.map((chunk) => (
            <details key={chunk.id} className={`trace-chunk${trace.cited_ids?.includes(chunk.id) ? " cited" : ""}`}>
              <summary>
                <span className="trace-chunk-header"><span className="trace-chunk-type">{chunk.record_type}</span><span className="trace-chunk-date">{chunk.date}</span>{typeof chunk.score === "number" && <span className="trace-chunk-score">Similarity {chunk.score.toFixed(3)}</span>}</span>
                {trace.cited_ids?.includes(chunk.id) ? "Cited in answer" : "Retrieved, not cited"}
              </summary>
              <p className="trace-source-text">{chunk.text || chunk.snippet}</p>
              <small className="trace-source-text">Record: {chunk.id}{"\n"}Patient: {chunk.patient_id}</small>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}
