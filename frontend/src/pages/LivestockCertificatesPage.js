import { useState } from "react";
import { Link } from "react-router-dom";
import { jsPDF } from "jspdf";
import Navigation from "../components/Navigation";
import Footer from "../components/Footer";
import { useCustomerAuth } from "../CustomerAuthContext";
import "./LivestockCertificatesPage.css";

const designs = [
  { name: "Heritage", ink: "#244b35", accent: "#b39a50", paper: "#faf5e5", border: 0 },
  { name: "Royal Registry", ink: "#172d50", accent: "#ba9b50", paper: "#fffef8", border: 1 },
  { name: "American Ranch", ink: "#684427", accent: "#906c40", paper: "#f2e3c7", border: 2 },
  { name: "Black & Gold", ink: "#202020", accent: "#b49442", paper: "#fff9e9", border: 3 },
  { name: "Pasture Reserve", ink: "#465c36", accent: "#81926b", paper: "#f2f3e5", border: 4 },
  { name: "Presidential", ink: "#263b59", accent: "#89949e", paper: "#fcfcf9", border: 5 },
  { name: "Old English", ink: "#473323", accent: "#998054", paper: "#f4ead5", border: 6 },
  { name: "Western Legacy", ink: "#523c2a", accent: "#a17c45", paper: "#eee5d6", border: 7 },
  { name: "Platinum", ink: "#313c43", accent: "#9ba7b2", paper: "#f8f9fa", border: 8 },
  { name: "Shiloh Signature", ink: "#173c2f", accent: "#bf9b46", paper: "#f9f4e6", border: 9 },
];
const fields = [
  ["farm", "Breeder / farm name", 80, true], ["animal", "Animal name", 80, true],
  ["tag", "Ear tag / permanent animal ID", 48, true], ["breed", "Breed", 48, true],
  ["sex", "Sex", 16, true], ["birth", "Birth date", 10, false, "date"],
  ["flock", "Flock ID", 40], ["registration", "Official breed registry reference (optional)", 60],
  ["birthType", "Birth type", 24], ["breedingType", "Breeding type", 24],
  ["genotype", "Genotype", 24], ["markings", "Color / distinguishing marks", 100],
  ["sire", "Sire name / ID", 80], ["dam", "Dam name / ID", 80],
  ["owner", "Current recorded owner", 80, true], ["ownerAddress", "Owner address (optional)", 120],
];
const emptyTransfer = () => ({ date: "", seller: "", buyer: "", reference: "" });

function frame(doc, design) {
  const { ink, accent, paper, border } = design;
  doc.setFillColor(paper); doc.rect(0, 0, 792, 612, "F");
  doc.setDrawColor(ink); doc.setLineWidth(border === 3 ? 6 : 2);
  doc.rect(19, 19, 754, 574);
  doc.setDrawColor(accent); doc.setLineWidth(1.2); doc.rect(28, 28, 736, 556);
  if (border % 2 === 0) doc.rect(33, 33, 726, 546);
  if (border === 5 || border === 8) {
    doc.setDrawColor(accent); doc.setLineWidth(3);
    doc.line(52, 66, 740, 66); doc.line(52, 546, 740, 546);
  }
  [[42,42,1,1],[750,42,-1,1],[42,570,1,-1],[750,570,-1,-1]].forEach(([x,y,sx,sy]) => {
    doc.setDrawColor(accent); doc.setLineWidth(1.3);
    doc.line(x,y,x+30*sx,y); doc.line(x,y,x,y+30*sy);
    if ([1,4,6,9].includes(border)) {
      doc.line(x+6*sx,y+22*sy,x+22*sx,y+6*sy);
      doc.circle(x+12*sx,y+12*sy,4);
    }
    if ([2,7].includes(border)) doc.circle(x+7*sx,y+7*sy,3,"S");
  });
  doc.setFont("times", "bold"); doc.setFontSize(54); doc.setTextColor("#d6d2c7");
  doc.text("UNISSUED PREVIEW",396,340,{align:"center",angle:22});
  doc.setFont("helvetica","bold"); doc.setFontSize(10); doc.setTextColor(ink);
  doc.text("DRAFT — NOT REGISTERED OR VALID AS A CERTIFICATE",396,561,{align:"center"});
}
function centered(doc, text, y, size, color, face = "normal") {
  doc.setFont("times",face); doc.setFontSize(size); doc.setTextColor(color);
  doc.text(doc.splitTextToSize(text,660),396,y,{align:"center"});
}
function entry(doc, label, value, x, y, width, ink, accent) {
  doc.setFont("helvetica","bold"); doc.setFontSize(8); doc.setTextColor(ink);
  doc.text(label.toUpperCase(), x, y);
  doc.setFont("helvetica","normal"); doc.setFontSize(11);
  const lines = doc.splitTextToSize(value || "—", width-8);
  doc.text(lines.slice(0,2),x,y+14);
  doc.setDrawColor(accent); doc.setLineWidth(.4); doc.line(x,y+35,x+width,y+35);
}
function createPreview(data, transfers, design) {
  const doc = new jsPDF({orientation:"landscape",unit:"pt",format:"letter"});
  frame(doc,design);
  centered(doc,data.farm || "Your farm",90,20,design.ink,"bold");
  centered(doc,"Certificate of Livestock Ownership",135,31,design.ink,"bold");
  centered(doc,data.animal || "Animal name",170,22,design.ink,"italic");
  fields.filter(([key])=>!["farm","animal"].includes(key)).forEach(([key,label],i)=>{
    entry(doc,label,data[key],64+(i%2)*342,202+Math.floor(i/2)*47,322,design.ink,design.accent);
  });
  doc.setFont("helvetica","normal"); doc.setFontSize(8);
  doc.text("Private breeder record; not official breed registration.",396,540,{align:"center"});
  doc.addPage();
  frame(doc,design);
  centered(doc,"Lifetime Ownership & Sales Record",94,28,design.ink,"bold");
  centered(doc,(data.animal || "Animal name")+"  |  ID: "+(data.tag || "Not entered"),125,13,design.ink);
  transfers.forEach((t,i)=>{
    const y=158+i*61;
    doc.setFont("helvetica","bold");doc.setFontSize(9);doc.setTextColor(design.ink);
    doc.text("TRANSFER "+String(i+1).padStart(2,"0"),64,y);
    [["Date",t.date],["Seller",t.seller],["New owner",t.buyer],["Signature / reference",t.reference]].forEach(([label,value],j)=>{
      entry(doc,label,value,64+j*170,y+12,158,design.ink,design.accent);
    });
  });
  return doc;
}
export default function LivestockCertificatesPage() {
  const {isAuthenticated,authLoading,profile}=useCustomerAuth();
  const [data,setData]=useState({breed:"Katahdin"});
  const [chosen,setChosen]=useState(0);
  const [transfers,setTransfers]=useState(()=>Array.from({length:6},emptyTransfer));
  const [error,setError]=useState("");
  const design=designs[chosen];
  function download(e) {
    e.preventDefault(); setError("");
    try { createPreview(data,transfers,design).save("livestock-certificate-UNISSUED-PREVIEW.pdf"); }
    catch { setError("Unable to generate the preview. Please try again."); }
  }
  return <div className="min-h-screen bg-[#f7f3e7]">
    <Navigation/>
    <main className="lc-studio">
      <header className="lc-heading"><p>SHILOH RIDGE FARM</p><h1>Livestock Certificate Studio</h1>
        <p>Fill in your animal record, choose a design and preview both sides.</p>
        <div className="lc-notice" role="status">Preview only — paid issuance, permanent storage, ownership updates and CertSig registration are not enabled. No payment is collected here.</div>
      </header>
      {!authLoading&&!isAuthenticated&&<div className="lc-notice"><Link to="/account/login?next=/certificates">Sign in</Link> or <Link to="/account/register?next=/certificates">create a breeder account</Link> using the farm's existing account system. Draft information is not saved yet.</div>}
      {profile&&<p>Signed in as {profile.full_name || profile.email}. Draft information is not saved yet.</p>}
      <form onSubmit={download}>
        <section className="lc-panel"><h2>1. Animal and breeder information</h2>
          <div className="lc-fields">{fields.map(([key,label,max,required,type])=><label key={key}>{label}{required?" *":""}<input type={type||"text"} required={!!required} maxLength={max} value={data[key]||""} onChange={e=>setData(d=>({...d,[key]:e.target.value}))}/></label>)}</div>
        </section>
        <section className="lc-panel"><h2>2. Choose from ten designs</h2><div className="lc-gallery">
          {designs.map((d,i)=><button key={d.name} type="button" aria-pressed={i===chosen} onClick={()=>setChosen(i)} className="lc-choice">
            <span className={"lc-mini lc-border-"+d.border} style={{background:d.paper,color:d.ink,borderColor:d.accent}}><small>YOUR FARM</small><strong>Certificate of<br/>Ownership</strong><span>◆</span><small>UNISSUED PREVIEW</small></span>{d.name}</button>)}
        </div></section>
        <section className="lc-panel"><h2>3. Lifetime sales history (optional)</h2><p>Six printed transfer entries. These are unverified draft details, not registered transfers.</p>
          {transfers.map((t,i)=><fieldset key={i} className="lc-transfer"><legend>Transfer {i+1}</legend><div className="lc-fields">{[["date","Sale date",10,"date"],["seller","Seller",36],["buyer","New owner",36],["reference","Signature / reference",36]].map(([k,l,m,type])=><label key={k}>{l}<input type={type||"text"} value={t[k]} maxLength={m} onChange={e=>setTransfers(ts=>ts.map((row,j)=>j===i?{...row,[k]:e.target.value}:row))}/></label>)}</div></fieldset>)}
        </section>
        <section className="lc-panel"><h2>4. Preview and print</h2>
          <div className={"lc-preview lc-border-"+design.border} style={{background:design.paper,color:design.ink,borderColor:design.accent}}>
            <p>{data.farm||"Your farm"}</p><h2>Certificate of Livestock Ownership</h2><h3>{data.animal||"Animal name"}</h3>
            <div className="lc-preview-fields">{fields.filter(([k])=>!["farm","animal"].includes(k)).map(([key,label])=><div key={key}><small>{label}</small><strong>{data[key]||"—"}</strong></div>)}</div>
            <p className="lc-watermark">UNISSUED PREVIEW — NOT REGISTERED</p>
          </div>
          <div className={"lc-preview lc-border-"+design.border} style={{background:design.paper,color:design.ink,borderColor:design.accent}}>
            <h2>Lifetime Ownership & Sales Record</h2><p>{data.animal||"Animal name"} · {data.tag||"Animal ID"}</p>
            {transfers.map((t,i)=><div className="lc-preview-transfer" key={i}><strong>Transfer {i+1}</strong><span>{t.date||"Date"} · {t.seller||"Seller"} → {t.buyer||"New owner"} · {t.reference||"Reference"}</span></div>)}
            <p className="lc-watermark">UNISSUED PREVIEW — NOT REGISTERED</p>
          </div>
          <div className="lc-actions"><button className="lc-primary" type="submit">Download two-page draft PDF</button><span>Planned issuance: $25 · Ownership update: $10</span></div>
          {error&&<p role="alert">{error}</p>}
        </section>
      </form>
    </main><Footer/>
  </div>;
}
