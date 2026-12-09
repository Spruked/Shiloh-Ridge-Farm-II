import { useState } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import Navigation from "../components/Navigation";
import Footer from "../components/Footer";
import { getApiBaseUrl } from "../lib/backend";
import { certificateDocument, DESIGNS, DESIGN_NAMES } from "../lib/lineageCertificate";

const API = getApiBaseUrl();
export default function CertificatesPage() {
  const [serial, setSerial] = useState("");
  const [design, setDesign] = useState("heritage");
  const [record, setRecord] = useState(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function verify(e) {
    e.preventDefault(); setRecord(null); setMessage(""); setBusy(true);
    try {
      const {data} = await axios.get(API + "/lineage-certificates/" + encodeURIComponent(serial.trim()));
      if (!data?.certificate || !data?.snapshot || !data?.hash) throw new Error("Invalid response");
      setRecord(data);
    } catch (e) {
      setMessage(e.response?.status === 404 ? "No matching farm certificate was found." : e.response?.status === 409 ? "Record integrity check failed. Please contact the farm." : "Certificate verification is currently unavailable. Please contact the farm.");
    } finally {setBusy(false);}
  }
  return <div className="min-h-screen bg-stone-100">
    <Navigation />
    <main className="mx-auto max-w-6xl px-5 py-12 space-y-10">
      <header className="text-center space-y-4">
        <img src="/logo-96.png" alt="Shiloh Ridge Farm logo" className="mx-auto w-24" width="96" height="96"/>
        <h1 className="text-4xl md:text-5xl font-serif text-green-950">Livestock Certificates of Lineage & Provenance</h1>
        <p className="text-lg text-stone-700 max-w-3xl mx-auto">Documenting the history behind our livestock in Maitland, Missouri. Shiloh Ridge Farm offers farm-issued lineage certificates to supplement breed registration and help buyers maintain accurate livestock records.</p>
      </header>
      <section className="bg-white rounded-xl p-6 space-y-3">
        <h2 className="text-2xl font-serif text-green-950">More than an ear tag</h2>
        <p>Knowing an animal's recorded parents and registration reference helps a breeder make informed decisions. Our certificates bring those details together in a printable document with a unique farm certificate number. Identity, birth date, breed, sex, markings, sire and dam are included where documented. Unknown information is identified rather than invented.</p>
        <p>Each certificate is generated from the farm's livestock records and includes a SHA-256 fingerprint of the recorded data. A certificate can be checked against the farm's stored record using the verification form below.</p>
        <h3 className="font-semibold text-green-900">Registration remains with the breed registry</h3>
        <p>For Katahdin sheep, a farm certificate supplements registration with Katahdin Hair Sheep International (KHSI) where applicable. It is not an official KHSI certificate, a registration transfer, genetic testing, a veterinary certificate, or independent proof of legal ownership. A certificate is not an NFT and does not require a blockchain wallet.</p>
        <h3 className="font-semibold text-green-900">Breeder signature and optional notarization</h3>
        <p>Ask the farm about a signed breeder declaration. If notarization is desired, a commissioned notary must complete the appropriate notarial act separately. Notarization does not independently establish pedigree or animal health.</p>
      </section>
      <section className="bg-white rounded-xl p-6 space-y-4">
        <h2 className="text-2xl font-serif text-green-950">Explore ten certificate designs</h2>
        <p>Choose a style to view a specimen. This is a design gallery, not an issued record or paid checkout.</p>
        <div className="flex flex-wrap gap-2">{DESIGNS.map(d=><button key={d} type="button" aria-pressed={design===d} onClick={()=>setDesign(d)} className={design===d?"rounded px-3 py-2 bg-green-900 text-white":"rounded px-3 py-2 border border-stone-300"}>{DESIGN_NAMES[d]}</button>)}</div>
        <iframe title={DESIGN_NAMES[design]+" specimen"} sandbox="" srcDoc={certificateDocument(design,{name:"Sample animal",tag:"SPECIMEN",breed:"Katahdin",sex:"Not recorded",dob:"Not recorded",sire:"Sample sire",dam:"Sample dam"},false)} className="w-full border" style={{height:760}}/>
      </section>
      <section className="bg-white rounded-xl p-6 space-y-4">
        <h2 className="text-2xl font-serif text-green-950">Verify a farm certificate</h2>
        <p>Enter the farm certificate number printed on your document. Compare the returned record with your certificate. Verification confirms the stored farm record and its fingerprint, not independent registry validation or a signature.</p>
        <form onSubmit={verify} className="flex flex-wrap gap-3">
          <label className="flex-1 min-w-[220px]">Certificate number<input required className="block w-full border rounded p-3" value={serial} onChange={e=>setSerial(e.target.value)} placeholder="SRF-LIN-..." maxLength={64}/></label>
          <button disabled={busy} className="self-end bg-green-900 text-white rounded px-5 py-3">{busy ? "Checking..." : "Verify record"}</button>
        </form>
        {message && <p role="status">{message}</p>}
        {record && <div><p className="font-semibold text-green-900">Stored farm record found: {record.certificate}</p><iframe title="Verified farm record" sandbox="" srcDoc={certificateDocument(record.design,{...record.snapshot,certificate:record.certificate,issued:record.issued,hash:record.hash},true)} className="w-full border" style={{height:760}}/></div>}
      </section>
      <section className="bg-green-950 text-white rounded-xl p-6 space-y-4">
        <h2 className="text-2xl font-serif">Request a lineage certificate</h2>
        <p>Contact Dominic Hanway about available livestock, registration documents and a farm-issued lineage certificate for your animal.</p>
        <div className="flex gap-5 flex-wrap"><Link to="/contact" className="underline">Contact Shiloh Ridge Farm</Link><Link to="/livestock" className="underline">Browse livestock</Link><Link to="/katahdin" className="underline">Katahdin sheep guide</Link></div>
      </section>
    </main>
    <Footer/>
  </div>;
}
