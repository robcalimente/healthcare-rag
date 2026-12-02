import { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { sendChat } from "../api";

const PATIENT_SUGGESTIONS = [
  "What medications is this patient currently on?",
  "What conditions has this patient been diagnosed with?",
  "Summarize this patient's recent visit history.",
];

const POPULATION_SUGGESTIONS = [
  "How many patients have hypertension?",
  "How many patients are taking lisinopril 10 MG Oral Tablet?",
  "How many patients have diabetes and hypertension?",
];

export default function ChatPanel({ mode, patientId, onNewTrace }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);

  const suggestions = mode === "patient" ? PATIENT_SUGGESTIONS : POPULATION_SUGGESTIONS;
  const disabled = mode === "patient" && !patientId;

  async function ask(question) {
    if (!question.trim() || disabled || loading) return;
    setError(null);
    setInput("");
    setMessages((m) => [...m, { role: "user", text: question }]);
    setLoading(true);
    try {
      const data = await sendChat({ mode, question, patientId });
      if (!active.current) return;
      setMessages((m) => [...m, { role: "assistant", text: data.answer, claims: data.claims, trace: data.trace, status: data.answer_status }]);
      onNewTrace(data.trace);
    } catch (err) {
      if (active.current) setError(err.message || "Something went wrong.");
    } finally {
      if (active.current) setLoading(false);
    }
  }

  return (
    <div className="chat-panel">
      <div className="chat-messages">
        {messages.length === 0 && (
          <div className="chat-empty">
            {disabled ? (
              <p>Select a patient to start asking questions about their chart.</p>
            ) : (
              <>
                <p>Try asking:</p>
                <div className="suggestion-list">
                  {suggestions.map((s) => (
                    <button key={s} className="suggestion-chip" onClick={() => ask(s)}>
                      {s}
                    </button>
                  ))}
                </div>
              </>
            )}
          </div>
        )}
        <AnimatePresence initial={false}>
          {messages.map((m, i) => (
            <motion.div
              key={i}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              className={`chat-message chat-message-${m.role}`}
            >
              {m.role === "assistant" && m.claims?.length > 0 ? (
                <>
                  <p className="answer-scope">{m.trace.router_path === "structured" ? "Complete list within the retained dataset" : "Summary of retrieved evidence"} · Reference date {m.trace.as_of}</p>
                  <ul className="answer-claims">
                    {m.claims.map((claim, claimIndex) => (
                      <li key={claimIndex}>
                        <span>{claim.text}</span>
                        <details className="claim-sources">
                          <summary>{claim.source_ids.length} source {claim.source_ids.length === 1 ? "record" : "records"}</summary>
                          {claim.source_ids.map((id) => {
                            const source = m.trace.retrieved.find((record) => record.id === id);
                            return source ? (
                              <div className="claim-source" key={id}>
                                <strong>{source.record_type} · {source.date}</strong>
                                <p>{source.text}</p>
                                <small>Record: {id}</small>
                              </div>
                            ) : null;
                          })}
                        </details>
                      </li>
                    ))}
                  </ul>
                </>
              ) : m.text}
              {m.role === "assistant" && m.trace && (
                <button className="answer-trace-button" onClick={() => onNewTrace(m.trace)}>View this answer's retrieval trace</button>
              )}
            </motion.div>
          ))}
        </AnimatePresence>
        {loading && (
          <div className="chat-message chat-message-assistant chat-loading">
            <span className="dot" />
            <span className="dot" />
            <span className="dot" />
          </div>
        )}
        {error && <div className="chat-error">{error}</div>}
      </div>

      <form
        className="chat-input-row"
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={
            disabled ? "Select a patient first..." : "Ask a question..."
          }
          disabled={disabled || loading}
        />
        <button type="submit" disabled={disabled || loading || !input.trim()}>
          Ask
        </button>
      </form>
    </div>
  );
}
