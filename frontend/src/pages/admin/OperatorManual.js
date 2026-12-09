import { useState } from "react";
import { jsPDF } from "jspdf";
import { Link } from "react-router-dom";
import handbook from "../../config/operatorHandbook.json";
import "./OperatorManual.css";
import "./OperatorManualScreenshots.css";

// Generate the handbook from the very same source as the online guide.
async function saveHandbook() {
  const screenshotData = new Map();
  await Promise.all(handbook.chapters.flatMap(chapter => (chapter.screenshots || []).map(async screenshot => {
    try {
      const response = await fetch(screenshot.src);
      if (!response.ok) return;
      const blob = await response.blob();
      const bitmap = await createImageBitmap(blob);
      const canvas = document.createElement("canvas");
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      canvas.getContext("2d").drawImage(bitmap, 0, 0);
      bitmap.close();
      const dataUrl = canvas.toDataURL("image/jpeg", 0.88);
      screenshotData.set(screenshot.src, dataUrl);
    } catch (_) { /* Keep the handbook readable when a screenshot file is unavailable. */ }
  })));
  const pdf = new jsPDF({ unit: "pt", format: "letter" });
  const W=612, H=792, left=48, width=W-96;
  const clean = s => String(s).replace(/\u2013|\u2014/g,"-").replace(/\u2019/g,"'").replace(/\u201c|\u201d/g,'"').replace(/\u2192/g," > ").replace(/\u00b7/g," | ");
  let y=0;
  function header(kicker) {
    pdf.setFillColor("#173d2c");pdf.rect(0,0,W,12,"F");
    pdf.setTextColor("#80612f");pdf.setFont("helvetica","bold");pdf.setFontSize(10);pdf.text(clean(kicker),left,45);
    y=70;
  }
  function page(kicker) { pdf.addPage();header(kicker); }
  function textBlock(text,size=11,style="normal",color="#25372d") {
    pdf.setFont("helvetica",style);pdf.setFontSize(size);pdf.setTextColor(color);
    const lines=pdf.splitTextToSize(clean(text),width);
    lines.forEach(line=>{
      if(y>H-64){
        page("SHILOH RIDGE FARM | CONTINUED");
        pdf.setFont("helvetica",style);pdf.setFontSize(size);pdf.setTextColor(color);
      }
      pdf.text(line,left,y);y+=size*1.42;
    });
    y+=10;
  }
  header("SHILOH RIDGE FARM | OWNER OPERATIONS");
  textBlock(handbook.title,30,"bold","#173d2c");textBlock(handbook.edition,13,"bold");
  textBlock(handbook.scope,11);
  textBlock("Contents",18,"bold");
  handbook.chapters.forEach((c,i)=>textBlock(String(i+1).padStart(2,"0")+"  "+c.title,10));
  handbook.chapters.forEach((c,i)=>{
    page("OPERATOR HANDBOOK | CHAPTER "+String(i+1).padStart(2,"0"));
    textBlock(c.title,25,"bold","#173d2c");
    textBlock(c.intro,12);textBlock("Module: "+c.path,10,"bold","#80612f");
    textBlock("Workflow callouts",12,"bold");
    textBlock(c.callouts.map((v,j)=>(j+1)+". "+v).join("  >  "),10);
    for (const screenshot of c.screenshots || []) {
      const data = screenshotData.get(screenshot.src);
      if (!data) continue;
      textBlock("Annotated running application screenshot",12,"bold");
      const dimensions = pdf.getImageProperties(data);
      const imageHeight = width * dimensions.height / dimensions.width;
      if (y + imageHeight > H - 64) page("OPERATOR HANDBOOK | SCREENSHOT CONTINUED");
      pdf.addImage(data,"JPEG",left,y,width,imageHeight);
      y += imageHeight + 8;
      textBlock(screenshot.caption,9,"normal","#536157");
    }
    textBlock("Procedure",13,"bold");
    c.steps.forEach((step,j)=>textBlock((j+1)+". "+step,11));
    textBlock("Operator check",13,"bold","#80612f");textBlock(c.caution,11);
  });
  const count=pdf.getNumberOfPages();
  for(let p=1;p<=count;p++){
    pdf.setPage(p);pdf.setDrawColor("#b7bdaf");pdf.line(left,H-42,W-left,H-42);
    pdf.setFont("helvetica","normal");pdf.setFontSize(9);pdf.setTextColor("#5c655c");
    pdf.text("Private operator reference | Shiloh Ridge Farm",left,H-27);
    pdf.text(p+" / "+count,W-left,H-27,{align:"right"});
  }
  pdf.save("Shiloh-Ridge-Operator-Handbook.pdf");
}

export default function OperatorManual() {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  return <main className="operator-manual">
    <header className="manual-header">
      <div className="manual-screen"><Link to="/admin/dashboard">Back to dashboard</Link>
      <button type="button" onClick={saveHandbook}>Download handbook PDF</button><button type="button" onClick={() => window.print()}>Print handbook</button></div>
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
        <div className="manual-map" aria-label="Procedure callout diagram">{c.callouts.map((label,j)=><span className="manual-callout" key={label}>{j+1}. {label}</span>)}</div>
        {c.screenshots?.length ? <div className="manual-screenshots">{c.screenshots.map(screenshot=><figure key={screenshot.src}><img src={screenshot.src} alt={screenshot.alt}/><figcaption>{screenshot.caption}</figcaption></figure>)}</div> : <p className="manual-diagram-note">Workflow diagram, not a screenshot of the running application.</p>}
        <ol className="manual-steps">{c.steps.map((step,j)=><li key={j}>{step}</li>)}</ol>
        <aside className="manual-caution"><strong>Operator check</strong><p>{c.caution}</p></aside>
      </article>;
    })}
    <footer>Private operator reference · Shiloh Ridge Farm · Do not include private records in shared copies.</footer>
  </main>;
}
