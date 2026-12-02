import { evalSummary } from "../data/evalSummary";
import { releaseEval } from "../data/releaseEval";

const pct = (value) => value == null ? "Not measured" : `${Math.round(value * 100)}%`;

export default function Methodology() {
  return (
    <main className="methodology">
      <section>
        <h2>Evidence you can inspect</h2>
        <p>Explore a retained dataset of 100 synthetic patients generated with Synthea. Supported lists and counts use complete database queries. Narrative questions retrieve relevant excerpts, and each generated claim links to its cited records.</p>
        <p>No real patient data is used. This is an engineering demonstration, not a clinically validated system.</p>
      </section>
      <section>
        <h2>What changed</h2>
        <ul>
          <li><strong>Complete patient lists:</strong> supported medication and condition questions query every matching stored row, without a top-k limit or an LLM generation step.</li>
          <li><strong>Explicit time and scope:</strong> the reference date is the latest encounter start in the dataset (falling back to the latest record start if no encounters exist). Active records have started by that date and have no stop date, or stop after it. Date boundaries use calendar days.</li>
          <li><strong>Traceable claims:</strong> expand an answer's sources to inspect record text and dates. Narrative citation IDs must exist in the supplied evidence; invalid citations cause the generated answer to be withheld. ID validation does not establish that the text supports the claim.</li>
          <li><strong>Consistent cohorts:</strong> population numerators and denominators both include living patients only. Unknown names, ambiguous matches, and unsupported counts request clarification.</li>
        </ul>
      </section>
      <section>
        <h2>Original questions, new implementation</h2>
        <p>The original August 9, 2026 run was manually graded. The new run checks exact structured outputs against the same 40 stored expected answers. These questions now use deterministic rendering, so this comparison measures the retrieval and routing change, not improved language-model reasoning.</p>
        <div className="eval-table-wrap"><table className="eval-table">
          <thead><tr><th>Question group</th><th>Original implementation</th><th>New implementation</th></tr></thead>
          <tbody>
            <tr><td>Patient lists · 20</td><td>{pct(evalSummary.by_mode.patient.answer_accuracy)}</td><td>{pct(releaseEval.legacy_by_mode.patient.answer_accuracy)}</td></tr>
            <tr><td>Population counts · 20</td><td>{pct(evalSummary.by_mode.population.answer_accuracy)}</td><td>{pct(releaseEval.legacy_by_mode.population.answer_accuracy)}</td></tr>
            <tr><td>Overall · 40</td><td>{pct(evalSummary.answer_accuracy)}</td><td>{pct(releaseEval.legacy_regression.answer_accuracy)}</td></tr>
          </tbody>
        </table></div>
      </section>
      <section>
        <h2>Expanded structured benchmark</h2>
        <p>{releaseEval.overall.n} questions generated reproducibly from the retained database, covering patient lists, condition counts, medication counts, percentages, paraphrases, and requests that require clarification. Expected answers come from direct SQL independent of the application router. The original generator's final slice excluded medication-count questions; the new generator allocates both domains explicitly.</p>
        <div className="eval-grid">
          <div className="eval-stat"><div className="eval-stat-value">{releaseEval.overall.correct}/{releaseEval.overall.n}</div><div className="eval-stat-label">Exact structured answers / expected clarifications</div></div>
          <div className="eval-stat"><div className="eval-stat-value">{pct(releaseEval.overall.mean_item_recall)}</div><div className="eval-stat-label">Mean item recall on nonempty patient lists</div></div>
          <div className="eval-stat"><div className="eval-stat-value">{releaseEval.by_split.held_out.correct}/{releaseEval.by_split.held_out.n}</div><div className="eval-stat-label">Held-out cases</div></div>
          <div className="eval-stat"><div className="eval-stat-value">{releaseEval.by_split.challenge.correct}/{releaseEval.by_split.challenge.n}</div><div className="eval-stat-label">Unsupported requests correctly clarified</div></div>
        </div>
        <p>Run: {releaseEval.run_at.slice(0, 10)}. The held-out set uses different patients with shared question templates and different population entity names. It is a development benchmark, not an independently authored clinical test set.</p>
        <p>Narrative answer accuracy, citation entailment, production latency, and model cost are not measured by this benchmark. Local route timings exclude model calls, network latency, and cold starts.</p>
        <p><a href="https://github.com/robcalimente/healthcare-rag/tree/main/backend/eval" target="_blank" rel="noreferrer">Evaluation scripts and run artifacts</a> include dataset and benchmark hashes for reproducibility.</p>
      </section>
      <section>
        <h2>Data limits</h2>
        <p>The retained dataset was prepared with a five-year cutoff. Older conditions and prescriptions may be absent even if still relevant, so a complete list here is not a lifetime chart or a guarantee of current clinical status. “No records found” describes this dataset only. Entries in the Synthea condition table can also include social findings and administrative situations.</p>
        <p>Narrative retrieval is bounded. Source text in the evidence viewer is exactly the excerpt supplied to the model, with up to 1,200 characters per record and a 14,000-character context budget. An unsupported answer is withheld; missing retrieval is never treated as proof that no records exist.</p>
        <p>Compound cohorts and historical counts are not supported yet. Descriptive population retrieval samples records and cannot establish prevalence. Clinical recommendations are outside the project's scope.</p>
      </section>
      <section>
        <h2>Implementation and hosting</h2>
        <p>FastAPI serves parameterized, read-only SQLite queries. Narrative search uses BAAI/bge-small-en-v1.5 embeddings through FastEmbed/ONNX, an in-memory float16 vector matrix, and SQLite chunk storage. Groq generates narrative claims. Structured answers work without an API key or embedding-model download.</p>
        <p>The corpus was sampled from 1,000 to 100 patients during development to fit a 512 MB hosting budget. Text is loaded on demand, and embeddings initialize on the first narrative request. That request can be slower than structured queries. Performance at 1,000 patients has not been established by this release.</p>
      </section>
    </main>
  );
}
