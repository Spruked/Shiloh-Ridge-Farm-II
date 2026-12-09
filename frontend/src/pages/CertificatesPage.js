import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import axios from "axios";
import Navigation from "../components/Navigation";
import Footer from "../components/Footer";
import { getApiBaseUrl } from "../lib/backend";
import { certificateDocument, DESIGNS, DESIGN_NAMES } from "../lib/lineageCertificate";
import { useCustomerAuth } from "../CustomerAuthContext";

const API = getApiBaseUrl();
const EMPTY = { breeder_name: "", farm_name: "", farm_logo: "", name: "", tag_number: "", animal_type: "Sheep", breed: "", sex: "", date_of_birth: "", color: "", sire_name: "", sire_tag: "", dam_name: "", dam_tag: "", registration_number: "", owner: "" };
const FIELDS = [
  ["breeder_name", "Breeder name", true], ["farm_name", "Farm or breeding program name", true],
  ["name", "Animal name", true], ["tag_number", "Ear tag / permanent ID", true],
  ["animal_type", "Animal type", false], ["breed", "Breed", false], ["sex", "Sex", false], ["date_of_birth", "Date of birth", false],
  ["color", "Color and markings", false], ["registration_number", "Breed registry / registration reference", false],
  ["sire_name", "Sire name", false], ["sire_tag", "Sire ID", false], ["dam_name", "Dam name", false], ["dam_tag", "Dam ID", false],
  ["owner", "Recorded owner (defaults to breeder)", false],
];

export default function CertificatesPage() {
  const [serial, setSerial] = useState(() => new URLSearchParams(window.location.search).get("serial") || "");
  const [design, setDesign] = useState("heritage");
  const [record, setRecord] = useState(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [checkoutMessage, setCheckoutMessage] = useState("");
  const { token, profile, isAuthenticated } = useCustomerAuth();
  const navigate = useNavigate();

  function update(field, value) { setForm(current => ({ ...current, [field]: value })); }
  function selectLogo(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 1024 * 1024) {
      setCheckoutMessage("Choose a PNG, JPEG, or WebP logo no larger than 1 MB.");
      event.target.value = "";
      return;
    }
    const reader = new FileReader();
    reader.onload = () => update("farm_logo", String(reader.result || ""));
    reader.onerror = () => setCheckoutMessage("The farm logo could not be read.");
    reader.readAsDataURL(file);
  }

  async function createDemoCertificate(event) {
    event.preventDefault();
    setCheckoutMessage("");
    if (!isAuthenticated) { navigate("/account/login?next=/certificates"); return; }
    setBusy(true);
    try {
      const { data } = await axios.post(API + "/certificate-commerce/demo", { ...form, design }, { headers: { Authorization: `Bearer ${token}` } });
      const verified = await axios.get(API + "/certificate-commerce/verify/" + encodeURIComponent(data.certificate));
      setCheckoutMessage(`Demo certificate ${data.certificate} was created, cryptographically verified, and saved to your account. It is not a paid commercial issuance and cannot be transferred.`);
      setSerial(data.certificate);
      setRecord(verified.data);
    } catch (e) {
      setCheckoutMessage(e.response?.data?.detail || e.message || "Certificate generation is unavailable.");
    } finally { setBusy(false); }
  }

  async function verify(e) {
    e?.preventDefault(); setRecord(null); setMessage(""); setBusy(true);
    try {
      let data;
      try { ({ data } = await axios.get(API + "/lineage-certificates/" + encodeURIComponent(serial.trim()))); }
      catch (firstError) {
        if (firstError.response?.status !== 404) throw firstError;
        ({ data } = await axios.get(API + "/certificate-commerce/verify/" + encodeURIComponent(serial.trim())));
      }
      if (!data?.certificate || !data?.snapshot || !data?.hash) throw new Error("Invalid response");
      setRecord(data);
    } catch (e) {
      setMessage(e.response?.status === 404 ? "No matching certificate was found." : e.response?.status === 409 ? "Record integrity or trusted signature check failed." : "Certificate verification is currently unavailable.");
    } finally { setBusy(false); }
  }

  useEffect(() => { if (serial) verify(); }, []);

  const draft = { ...form, name: form.name || "Your animal", tag: form.tag_number || "ANIMAL ID", dob: form.date_of_birth, sire: [form.sire_name, form.sire_tag].filter(Boolean).join(" / "), dam: [form.dam_name, form.dam_tag].filter(Boolean).join(" / "), registration: form.registration_number, owner: form.owner || form.breeder_name, commercial: true };

  return <div className="min-h-screen bg-stone-100">
    <Navigation />
    <main className="mx-auto max-w-6xl px-5 py-12 space-y-8">
      <header className="text-center space-y-4">
        <h1 className="text-4xl md:text-5xl font-serif text-green-950">Livestock Certificate Studio</h1>
        <p className="text-lg text-stone-700 max-w-3xl mx-auto">A certificate service for breeders. Enter your farm and animal records, preview a two-sided design, and keep signed certificates in your account.</p>
        {!isAuthenticated && <p className="text-sm">Start by <Link className="underline text-green-900" to="/account/register?next=/certificates">creating a breeder account</Link> or <Link className="underline text-green-900" to="/account/login?next=/certificates">signing in</Link>.</p>}
        {profile && <p className="text-sm text-stone-600">Signed in as {profile.full_name || profile.email}</p>}
      </header>

      <form onSubmit={createDemoCertificate} className="space-y-8">
        <section className="bg-white rounded-xl p-6 space-y-4">
          <h2 className="text-2xl font-serif text-green-950">1. Breeder and farm identity</h2>
          <p className="text-stone-600">This identity is printed as the animal’s breeder. It is not replaced by Shiloh Ridge Farm.</p>
          <div className="grid gap-4 md:grid-cols-2">{FIELDS.slice(0, 2).map(([key, label, required]) => <label key={key} className="grid gap-1 text-sm font-medium">{label}<input disabled={!isAuthenticated} required={required} maxLength={120} value={form[key]} onChange={e => update(key, e.target.value)} className="rounded border p-3 disabled:bg-stone-100"/></label>)}</div>
          <label className="grid gap-1 text-sm font-medium">Farm logo (optional PNG, JPEG, WebP; max 1 MB)<input disabled={!isAuthenticated} type="file" accept="image/png,image/jpeg,image/webp" onChange={selectLogo} className="rounded border p-3 disabled:bg-stone-100"/></label>
          {form.farm_logo && <div className="flex items-center gap-3"><img src={form.farm_logo} alt="Your farm logo preview" className="h-16 w-16 object-contain border rounded"/><button type="button" className="underline" onClick={() => update("farm_logo", "")}>Remove logo</button></div>}
        </section>

        <section className="bg-white rounded-xl p-6 space-y-4">
          <h2 className="text-2xl font-serif text-green-950">2. Enter your animal record</h2>
          <p className="text-sm text-stone-600">You provide the animal’s identification and pedigree. Unknown or omitted details are printed as not recorded; the service does not look up or change Shiloh Ridge inventory.</p>
          <div className="grid gap-4 md:grid-cols-2">{FIELDS.slice(2).map(([key, label, required]) => <label key={key} className="grid gap-1 text-sm font-medium">{label}<input disabled={!isAuthenticated} required={required} maxLength={key === "tag_number" ? 80 : 120} type={key === "date_of_birth" ? "date" : "text"} value={form[key]} onChange={e => update(key, e.target.value)} className="rounded border p-3 disabled:bg-stone-100"/></label>)}</div>
        </section>

        <section className="bg-white rounded-xl p-6 space-y-4">
          <h2 className="text-2xl font-serif text-green-950">3. Select one of ten designs</h2>
          <div className="flex flex-wrap gap-2">{DESIGNS.map(d=><button key={d} type="button" aria-pressed={design===d} onClick={()=>setDesign(d)} className={design===d?"rounded px-3 py-2 bg-green-900 text-white":"rounded px-3 py-2 border border-stone-300"}>{DESIGN_NAMES[d]}</button>)}</div>
          <h3 className="font-semibold text-green-900">Two-sided preview</h3>
          <iframe title={DESIGN_NAMES[design]+" two-sided certificate preview"} sandbox="" srcDoc={certificateDocument(design,draft,false,[])} className="w-full border bg-stone-100" style={{height:1220}}/>
        </section>

        <section className="bg-white rounded-xl p-6 space-y-4">
          <h2 className="text-2xl font-serif text-green-950">4. Generate a demo certificate</h2>
          <p className="rounded border border-amber-300 bg-amber-50 p-4 text-amber-950"><strong>Free demo mode.</strong> This creates a locally signed, watermarked sample in your account without opening checkout or charging a payment method. Demo certificates are for preview and print testing; they do not represent paid issuance, transferable ownership, or registry validation.</p>
          <p className="text-sm text-stone-600">The demo includes both print sides and six printed transfer spaces. Paid commercial issuance remains $25; paid ownership transfer and regeneration remain $10 when checkout is enabled.</p>
          <button type="submit" disabled={busy || !isAuthenticated} className="rounded bg-green-900 px-5 py-3 font-semibold text-white disabled:opacity-50">{busy ? "Creating signed demo…" : isAuthenticated ? "Generate free demo certificate" : "Create an account or sign in first"}</button>
          {checkoutMessage && <p role="alert" className="text-red-800">{checkoutMessage}</p>}
        </section>
      </form>

      <section className="bg-white rounded-xl p-6 space-y-4">
        <h2 className="text-2xl font-serif text-green-950">Verify a certificate</h2>
        <p>Verification checks the stored certificate fingerprint and local Ed25519 signature against the service’s trusted signing key. It does not independently validate registry status, pedigree, health, or legal title.</p>
        <form onSubmit={verify} className="flex flex-wrap gap-3"><label className="flex-1 min-w-[220px]">Certificate number<input required className="block w-full border rounded p-3" value={serial} onChange={e=>setSerial(e.target.value)} placeholder="SRF-LIN-… or SRF-OWN-…" maxLength={64}/></label><button disabled={busy} className="self-end bg-green-900 text-white rounded px-5 py-3">{busy ? "Checking…" : "Verify record"}</button></form>
        {message && <p role="status">{message}</p>}
        {record && <div><p className="font-semibold text-green-900">{record.demo ? "Signed demo record" : "Signed record verified"}: {record.certificate}</p><iframe title="Verified certificate" sandbox="" srcDoc={certificateDocument(record.design,{...record.snapshot,certificate:record.certificate,issued:record.issued,hash:record.hash,certsig:record.certsig,demo:Boolean(record.demo),commercial:Boolean(record.snapshot?.farm_name)},true)} className="w-full border" style={{height:1220}}/></div>}
      </section>
    </main>
    <Footer/>
  </div>;
}
