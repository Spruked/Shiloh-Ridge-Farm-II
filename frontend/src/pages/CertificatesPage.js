import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import axios from "axios";
import Navigation from "../components/Navigation";
import Footer from "../components/Footer";
import { getApiBaseUrl } from "../lib/backend";
import { certificateDocument, DESIGNS, DESIGN_NAMES } from "../lib/lineageCertificate";
import { useCustomerAuth } from "../CustomerAuthContext";

const API = getApiBaseUrl();
export default function CertificatesPage() {
  const [serial, setSerial] = useState(() => new URLSearchParams(window.location.search).get("serial") || "");
  const [design, setDesign] = useState("heritage");
  const [record, setRecord] = useState(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [animals, setAnimals] = useState([]);
  const [livestockId, setLivestockId] = useState("");
  const [checkoutMessage, setCheckoutMessage] = useState("");
  const { token, isAuthenticated } = useCustomerAuth();
  const navigate = useNavigate();
  useEffect(() => {
    let active = true;
    axios.get(API + "/livestock").then(({ data }) => {
      if (active) setAnimals((data || []).filter(a => a.tag_number && a.sire_name && a.dam_name && !a.requires_review));
    }).catch(() => { if (active) setAnimals([]); });
    return () => { active = false; };
  }, []);
  async function startCheckout() {
    setCheckoutMessage("");
    if (!isAuthenticated) { navigate("/account/login?next=/certificates"); return; }
    if (!livestockId) { setCheckoutMessage("Choose a reviewed animal record first."); return; }
    setBusy(true);
    try {
      const { data } = await axios.post(API + "/certificate-commerce/checkout", { livestock_id: livestockId, design }, { headers: { Authorization: `Bearer ${token}` } });
      if (!data?.checkout_url) throw new Error("The payment provider did not return a checkout link.");
      window.location.assign(data.checkout_url);
    } catch (e) {
      setCheckoutMessage(e.response?.data?.detail || e.message || "Checkout is unavailable.");
    } finally { setBusy(false); }
  }
  async function verify(e) {
    e?.preventDefault(); setRecord(null); setMessage(""); setBusy(true);
    try {
      let data;
      try {
        ({ data } = await axios.get(API + "/lineage-certificates/" + encodeURIComponent(serial.trim())));
      } catch (firstError) {
        if (firstError.response?.status !== 404) throw firstError;
        ({ data } = await axios.get(API + "/certificate-commerce/verify/" + encodeURIComponent(serial.trim())));
      }
      if (!data?.certificate || !data?.snapshot || !data?.hash) throw new Error("Invalid response");
      setRecord(data);
    } catch (e) {
      setMessage(e.response?.status === 404 ? "No matching farm certificate was found." : e.response?.status === 409 ? "Record integrity check failed. Please contact the farm." : "Certificate verification is currently unavailable. Please contact the farm.");
    } finally {setBusy(false);}
  }
  useEffect(() => { if (serial) verify(); }, []);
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
        <p>New certificates include a SHA-256 fingerprint and a farm-local Ed25519 CertSig digital signature over the recorded identity and lineage. Public lookup checks both against the stored farm record.</p>
        <h3 className="font-semibold text-green-900">Registration remains with the breed registry</h3>
        <p>For Katahdin sheep, a farm certificate supplements registration with Katahdin Hair Sheep International (KHSI) where applicable. It is not an official KHSI certificate, a registration transfer, genetic testing, a veterinary certificate, or independent proof of legal ownership. A certificate is not an NFT and does not require a blockchain wallet.</p>
        <h3 className="font-semibold text-green-900">Digital signature and optional notarization</h3>
        <p>New records carry the farm's CertSig Ed25519 signature. It verifies that the certificate data matches the signed record. If notarization is desired, a commissioned notary must complete the appropriate notarial act separately. Neither a digital signature nor notarization independently proves pedigree, legal title, or animal health.</p>
      </section>
      <section className="bg-white rounded-xl p-6 space-y-4">
        <h2 className="text-2xl font-serif text-green-950">Choose a certificate design</h2>
        <p>Ten designs are available for paid issuance from reviewed farm livestock records. A completed card payment creates a certificate and records the initial farm-to-customer transfer.</p>
        <div className="flex flex-wrap gap-2">{DESIGNS.map(d=><button key={d} type="button" aria-pressed={design===d} onClick={()=>setDesign(d)} className={design===d?"rounded px-3 py-2 bg-green-900 text-white":"rounded px-3 py-2 border border-stone-300"}>{DESIGN_NAMES[d]}</button>)}</div>
        <iframe title={DESIGN_NAMES[design]+" specimen"} sandbox="" srcDoc={certificateDocument(design,{name:"Sample animal",tag:"SPECIMEN",breed:"Katahdin",sex:"Not recorded",dob:"Not recorded",sire:"Sample sire",dam:"Sample dam"},false)} className="w-full border" style={{height:760}}/>
        <div className="grid gap-4 md:grid-cols-[1fr,auto] md:items-end">
          <label className="space-y-1">Reviewed farm animal<select className="block w-full rounded border border-stone-300 p-3" value={livestockId} onChange={e=>setLivestockId(e.target.value)}><option value="">Select animal</option>{animals.map(a=><option key={a.id} value={a.id}>{a.name || a.tag_number} · {a.tag_number} · {a.animal_type}</option>)}</select></label>
          <button type="button" onClick={startCheckout} disabled={busy || animals.length === 0} className="rounded bg-green-900 px-5 py-3 font-semibold text-white disabled:opacity-50">{busy ? "Opening secure checkout…" : "Purchase certificate · $25.00"}</button>
        </div>
        {animals.length === 0 && <p role="status">No reviewed animal records with recorded parentage are currently eligible for issuance.</p>}
        {checkoutMessage && <p role="alert" className="text-red-800">{checkoutMessage}</p>}
        <p className="text-sm text-stone-600">Payment is collected by Stripe. The certificate is issued only after Stripe confirms payment. Sign in or create a customer account to keep it in your certificate library.</p>
      </section>
      <section className="bg-white rounded-xl p-6 space-y-4">
        <h2 className="text-2xl font-serif text-green-950">Verify a farm certificate</h2>
        <p>Enter the farm certificate number printed on your document. Compare the returned record with your certificate. Verification checks the stored farm record, its fingerprint, and its CertSig signature where one is present. It does not independently validate registry status, pedigree, health, or legal ownership.</p>
        <form onSubmit={verify} className="flex flex-wrap gap-3">
          <label className="flex-1 min-w-[220px]">Certificate number<input required className="block w-full border rounded p-3" value={serial} onChange={e=>setSerial(e.target.value)} placeholder="SRF-LIN-... or SRF-OWN-..." maxLength={64}/></label>
          <button disabled={busy} className="self-end bg-green-900 text-white rounded px-5 py-3">{busy ? "Checking..." : "Verify record"}</button>
        </form>
        {message && <p role="status">{message}</p>}
        {record && <div><p className="font-semibold text-green-900">{record.certsig_status === "legacy_unsigned" ? "Legacy record fingerprint verified; this certificate predates CertSig signing:" : "Stored farm record and CertSig signature verified:"} {record.certificate}</p><iframe title="Verified farm record" sandbox="" srcDoc={certificateDocument(record.design,{...record.snapshot,certificate:record.certificate,issued:record.issued,hash:record.hash,certsig:record.certsig},true)} className="w-full border" style={{height:760}}/></div>}
      </section>
      <section className="bg-green-950 text-white rounded-xl p-6 space-y-4">
        <h2 className="text-2xl font-serif">Need an animal record added?</h2>
        <p>If the animal is not listed for certificate issuance, contact the farm to review its source livestock record. A certificate can only be issued from a reviewed record with a tag and both recorded parents.</p>
        <div className="flex gap-5 flex-wrap"><Link to="/contact" className="underline">Contact Shiloh Ridge Farm</Link><Link to="/livestock" className="underline">Browse livestock</Link><Link to="/katahdin" className="underline">Katahdin sheep guide</Link></div>
      </section>
    </main>
    <Footer/>
  </div>;
}
