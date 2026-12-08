import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import { getApiBaseUrl, adminAuthHeader } from "../../lib/backend";
import { certificateDocument, DESIGNS } from "../../lib/lineageCertificate";

const API = getApiBaseUrl();
const names = ["Heritage", "Modern Record", "Ranch Classic", "Pasture Botanical", "Gold Prestige"];
const field = (animal, name) => animal?.[name] || "";
function draft(animal) {
  return {
    name: field(animal, "name") || field(animal, "tag_number"), tag: field(animal, "tag_number"),
    breed: field(animal, "breed"), sex: field(animal, "sex"), dob: field(animal, "date_of_birth"),
    color: field(animal, "color"), registration: field(animal, "registration_number"),
    sire: [animal?.sire_name, animal?.sire_tag].filter(Boolean).join(" / "),
    dam: [animal?.dam_name, animal?.dam_tag].filter(Boolean).join(" / "), owner: "Not stated",
  };
}
export default function LineageManagement() {
  const [animals, setAnimals] = useState([]);
  const [id, setId] = useState("");
  const [design, setDesign] = useState("heritage");
  const [issued, setIssued] = useState(null);
  const [records, setRecords] = useState([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const frame = useRef(null);
  useEffect(() => {
    axios.get(API + "/livestock").then(r => setAnimals(r.data)).catch(() => setMessage("Unable to load livestock."));
    axios.get(API + "/lineage-certificates", {headers: adminAuthHeader()}).then(r => setRecords(r.data)).catch(() => setMessage("Certificate service unavailable. The preview can still be reviewed."));
  }, []);
  const animal = animals.find(a => String(a.id || a._id) === id);
  const values = issued ? {...issued.snapshot, certificate: issued.certificate, issued: issued.issued, hash: issued.hash} : draft(animal);
  async function issue() {
    setBusy(true); setMessage("");
    try {
      const {data} = await axios.post(API + "/lineage-certificates", {livestock_id: id, design, confirmed}, {headers: adminAuthHeader()});
      setIssued(data); setRecords(old => [data, ...old]); setConfirmed(false);
    } catch(e) {setMessage(typeof e.response?.data?.detail === "string" ? e.response.data.detail : "Unable to issue certificate.");}
    finally {setBusy(false);}
  }
  return <section className="min-h-screen bg-stone-100 p-5">
    <div className="mx-auto max-w-7xl space-y-5">
      <Link className="text-green-800 underline" to="/admin/dashboard">Back to administration</Link>
      <h1 className="text-3xl font-serif text-green-950">Livestock Lineage Certificates</h1>
      <p>Farm-issued documentation, independent of NFT minting. Review the livestock record before issuance. The certificate requires an authorized farm signature.</p>
      {message && <p role="alert" className="rounded bg-amber-100 p-3">{message}</p>}
      <div className="flex flex-wrap gap-4 items-end">
        <label>Livestock<select className="block border rounded p-2" value={id} onChange={e => {setId(e.target.value);setIssued(null);setConfirmed(false);}}>
          <option value="">Select animal</option>
          {animals.map(a => <option key={a.id || a._id} value={a.id || a._id}>{a.tag_number || a.id} — {a.name || a.breed || "Livestock"}</option>)}
        </select></label>
        <label>Design<select className="block border rounded p-2" value={design} onChange={e => {setDesign(e.target.value);setIssued(null);setConfirmed(false);}}>
          {DESIGNS.map((d,i) => <option key={d} value={d}>{names[i]}</option>)}
        </select></label>
        <button className="rounded bg-green-900 text-white p-2 disabled:opacity-50" disabled={!issued} onClick={() => frame.current?.contentWindow?.print()}>Print / Save PDF</button>
      </div>
      <iframe title="Certificate preview" ref={frame} srcDoc={certificateDocument(issued?.design || design, values, Boolean(issued))} className="w-full border bg-white" style={{height: 760}} />
      <label className="flex items-center gap-2"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} disabled={!animal || Boolean(issued)}/> I reviewed the recorded identity and both parents and authorize creation of this farm record.</label>
      <button className="rounded bg-green-900 text-white p-3 disabled:opacity-50" disabled={!animal || !confirmed || busy || Boolean(issued)} onClick={issue}>{busy ? "Issuing..." : "Issue lineage certificate"}</button>
      <h2 className="text-xl font-semibold">Issued records</h2>
      {records.map(r => <button className="block underline text-green-900" key={r.certificate} onClick={() => {setIssued(r);setConfirmed(false);}}>{r.snapshot?.tag} — {r.certificate}</button>)}
    </div>
  </section>;
}
