import { useState } from "react";
import { Link } from "react-router-dom";
import handbook from "../../config/operatorHandbook.json";
import "./OperatorManual.css";

export default function OperatorManual() {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  return <main className="operator-manual">
    <header className="manual-header">
      <div className="manual-screen"><Link to="/admin/dashboard">Back to dashboard</Link>
      <button type="button" onClick={() => window.print()}>Print / Save handbook as PDF</button></div>
      <p className="manual-kicker">SHILOH RIDGE FARM · OWNER OPERATIONS</p>
      <h1>{handbook.title}</h1><p>{handbook.edition}</p><p className="manual-scope">{handbook.scope}</p>
    </header>
    <nav className="manual-toc" aria-label="Handbook contents"><h2>Contents</h2>
      <ol>{handbook.chapters.map((c,i)=><li key={c.title}><a href={"#chapter-"+(i+1)} onClick={()=>setQuery("")}>{c.title}</a></li>)}</ol>
    </nav>
    <label className="manual-screen manual-search">Find a procedure<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search modules or tasks"/></label>
    {handbook.chapters.map((c,i)=>{
      const match = !q || JSON.stringify(c).toLowerCase().includes(q);
      return <article id={"chapter-"+(i+1)} key={c.title} className={"manual-chapter"+(match?"":" manual-filtered")}>
        <div className="manual-chapter-heading"><span>CHAPTER {String(i+1).padStart(2,"0")}</span><h2>{c.title}</h2><p>{c.intro}</p><Link className="manual-screen" to={c.path}>Open module</Link></div>
        <div className="manual-map" aria-label="Procedure callout diagram"><span>1. Open module</span><span aria-hidden="true">→</span><span>2. Review and enter</span><span aria-hidden="true">→</span><span>3. Save or verify</span></div>
        <p className="manual-diagram-note">Workflow diagram, not a screenshot of the running application.</p>
        <ol className="manual-steps">{c.steps.map((step,j)=><li key={j}>{step}</li>)}</ol>
        <aside className="manual-caution"><strong>Operator check</strong><p>{c.caution}</p></aside>
      </article>;
    })}
    <footer>Private operator reference · Shiloh Ridge Farm · Do not include private records in shared copies.</footer>
  </main>;
}
