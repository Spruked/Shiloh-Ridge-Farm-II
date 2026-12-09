import { useEffect, useMemo, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { Download, LogOut, PackageCheck, RefreshCw, UploadCloud } from "lucide-react";
import { toast } from "sonner";

import Navigation from "../components/Navigation";
import PriceTicker from "../components/PriceTicker";
import Footer from "../components/Footer";
import { Alert, AlertDescription } from "../components/ui/alert";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/buttons";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Textarea } from "../components/ui/textarea";
import { useCustomerAuth } from "../CustomerAuthContext";
import { getApiBaseUrl } from "../lib/backend";
import { certificateDocument } from "../lib/lineageCertificate";

const API = getApiBaseUrl();

const asRecordList = value => Array.isArray(value) ? value.filter(item => item && typeof item === "object") : [];

function CustomerDashboardPage() {
  const { token, profile, isAuthenticated, authLoading, logout, updateProfile, uploadProfilePhoto } = useCustomerAuth();
  const [orders, setOrders] = useState([]);
  const [certificates, setCertificates] = useState([]);
  const [ownershipHistory, setOwnershipHistory] = useState({});
  const [incomingTransfers, setIncomingTransfers] = useState([]);
  const [recipientEmails, setRecipientEmails] = useState({});
  const [checkoutNotice, setCheckoutNotice] = useState("");
  const [loadingOrders, setLoadingOrders] = useState(true);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    full_name: "",
    phone: "",
    address: "",
    notes: "",
  });

  useEffect(() => {
    if (profile) {
      setForm({
        full_name: profile.full_name || "",
        phone: profile.phone || "",
        address: profile.address || "",
        notes: profile.notes || "",
      });
    }
  }, [profile]);

  useEffect(() => {
    if (!token) {
      setLoadingOrders(false);
      return;
    }

    let cancelled = false;
    async function fetchOrders() {
      try {
        const headers = { Authorization: `Bearer ${token}` };
        const [ordersResponse, certificatesResponse, transfersResponse] = await Promise.all([
          fetch(`${API}/customer/orders`, { headers }),
          fetch(`${API}/certificate-commerce/customer/certificates`, { headers }),
          fetch(`${API}/certificate-commerce/customer/transfers`, { headers }),
        ]);
        const [ordersPayload, certificatesPayload, transfersPayload] = await Promise.all([
          ordersResponse.json(), certificatesResponse.json(), transfersResponse.json(),
        ]);
        if (!ordersResponse.ok) throw new Error(ordersPayload.detail || "Unable to load orders");
        const ordersData = asRecordList(ordersPayload);
        const certificatesData = asRecordList(certificatesPayload).filter(certificate => typeof certificate.certificate === "string");
        const transfersData = asRecordList(transfersPayload);
        if (!cancelled) {
          setOrders(ordersData);
          if (certificatesResponse.ok) {
            setCertificates(certificatesData);
            const histories = await Promise.all(certificatesData.map(async certificate => {
              const response = await fetch(`${API}/certificate-commerce/customer/certificates/${encodeURIComponent(certificate.certificate)}/ownership`, { headers });
              if (!response.ok) return [certificate.certificate, []];
              return [certificate.certificate, asRecordList(await response.json())];
            }));
            if (!cancelled) setOwnershipHistory(Object.fromEntries(histories));
          }
          if (transfersResponse.ok) setIncomingTransfers(transfersData);
        }
      } catch (error) {
        if (!cancelled) {
          toast.error(error.message);
        }
      } finally {
        if (!cancelled) {
          setLoadingOrders(false);
        }
      }
    }

    fetchOrders();
    return () => {
      cancelled = true;
    };
  }, [token]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const sessionId = params.get("session_id");
    if (params.get("certificate_checkout") === "cancelled" || params.get("transfer_checkout") === "cancelled" || params.get("certificate_regeneration") === "cancelled") {
      setCheckoutNotice("Checkout was cancelled. No payment was confirmed.");
      return;
    }
    if (!token || !sessionId) return;
    let cancelled = false;
    async function checkPayment() {
      for (let attempt = 0; attempt < 30 && !cancelled; attempt += 1) {
        try {
          const response = await fetch(`${API}/certificate-commerce/customer/checkout/${encodeURIComponent(sessionId)}`, { headers: { Authorization: `Bearer ${token}` } });
          const result = await response.json();
          if (response.ok && ["paid_issued", "pending", "regenerated", "payment_review", "expired"].includes(result.status)) {
            if (result.status === "paid_issued") setCheckoutNotice(`Payment confirmed. Certificate ${result.certificate} is now in your library.`);
            else if (result.status === "pending") setCheckoutNotice(`Payment confirmed for ${result.certificate}. The new owner can accept the transfer from their customer account.`);
            else if (result.status === "regenerated") setCheckoutNotice(`Payment confirmed. Regenerated certificate ${result.certificate} is now in your library.`);
            else if (result.status === "payment_review") setCheckoutNotice("Payment needs farm review. Please contact Shiloh Ridge Farm before paying again.");
            else setCheckoutNotice("The hosted checkout expired before payment was confirmed.");
            if (result.status === "paid_issued" || result.status === "regenerated") {
              const libraryResponse = await fetch(`${API}/certificate-commerce/customer/certificates`, { headers: { Authorization: `Bearer ${token}` } });
              if (libraryResponse.ok && !cancelled) setCertificates(asRecordList(await libraryResponse.json()));
            }
            return;
          }
        } catch (_) { /* Continue checking the signed provider result. */ }
        await new Promise(resolve => setTimeout(resolve, 2000));
      }
      if (!cancelled) setCheckoutNotice("Payment confirmation is still processing. Refresh this page shortly; certificates appear only after provider confirmation.");
    }
    checkPayment();
    return () => { cancelled = true; };
  }, [token]);

  const activeOrders = useMemo(
    () => orders.filter((order) => !["completed", "cancelled"].includes(order.status)),
    [orders],
  );

  if (authLoading) {
    return <div className="min-h-screen flex items-center justify-center">Loading...</div>;
  }

  if (!isAuthenticated) {
    return <Navigate to="/account/login" replace />;
  }

  async function handleSaveProfile(event) {
    event.preventDefault();
    setSaving(true);
    try {
      await updateProfile(form);
      toast.success("Profile updated");
    } catch (error) {
      toast.error(error.message);
    } finally {
      setSaving(false);
    }
  }

  async function handlePhotoUpload(event) {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    try {
      await uploadProfilePhoto(file);
      toast.success("Profile photo updated");
    } catch (error) {
      toast.error(error.message);
    }
  }

  async function openInvoice(orderId) {
    const response = await fetch(`${API}/customer/orders/${orderId}/invoice`, {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    });
    if (!response.ok) {
      toast.error("Invoice not available");
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank", "noopener,noreferrer");
  }

  async function requestTransfer(certificate) {
    const recipient_email = (recipientEmails[certificate] || "").trim();
    if (!recipient_email) return;
    try {
      const response = await fetch(`${API}/certificate-commerce/customer/certificates/${encodeURIComponent(certificate)}/transfers`, {
        method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ recipient_email }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not request transfer");
      if (data.checkout_url) { window.location.assign(data.checkout_url); return; }
      toast.success("Transfer request is already awaiting the new owner's acceptance.");
      setRecipientEmails(current => ({ ...current, [certificate]: "" }));
    } catch (error) { toast.error(error.message); }
  }

  async function regenerateCertificate(certificate) {
    try {
      const response = await fetch(`${API}/certificate-commerce/customer/certificates/${encodeURIComponent(certificate)}/regenerate/checkout`, {
        method: "POST", headers: { Authorization: `Bearer ${token}` },
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not open regeneration checkout");
      if (!data.checkout_url) throw new Error("The payment provider did not return a checkout link.");
      window.location.assign(data.checkout_url);
    } catch (error) { toast.error(error.message); }
  }

  async function acceptTransfer(requestId) {
    try {
      const response = await fetch(`${API}/certificate-commerce/customer/transfers/${encodeURIComponent(requestId)}/accept`, {
        method: "POST", headers: { Authorization: `Bearer ${token}` },
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not accept transfer");
      toast.success(`Ownership record updated for ${data.certificate}`);
      setIncomingTransfers(current => current.filter(item => item.id !== requestId));
      const libraryResponse = await fetch(`${API}/certificate-commerce/customer/certificates`, { headers: { Authorization: `Bearer ${token}` } });
      if (libraryResponse.ok) {
        const library = asRecordList(await libraryResponse.json());
        setCertificates(library);
        const events = await Promise.all(library.map(async certificate => {
          const response = await fetch(`${API}/certificate-commerce/customer/certificates/${encodeURIComponent(certificate.certificate)}/ownership`, { headers: { Authorization: `Bearer ${token}` } });
          return [certificate.certificate, response.ok ? await response.json() : []];
        }));
        setOwnershipHistory(Object.fromEntries(events));
      }
    } catch (error) { toast.error(error.message); }
  }

  async function printCertificate(certificate) {
    try {
      const response = await fetch(`${API}/certificate-commerce/customer/certificates/${encodeURIComponent(certificate.certificate)}/ownership`, { headers: { Authorization: `Bearer ${token}` } });
      const history = await response.json();
      if (!response.ok) throw new Error(history.detail || "Could not load ownership history");
      const printWindow = window.open("", "_blank");
      if (!printWindow) throw new Error("Allow pop-ups to print or save the certificate PDF.");
      printWindow.opener = null;
      printWindow.document.open();
      printWindow.document.write(certificateDocument(certificate.design, {
        ...certificate.snapshot,
        certificate: certificate.certificate,
        issued: certificate.issued,
        hash: certificate.hash,
        certsig: certificate.certsig,
        demo: Boolean(certificate.demo),
        commercial: Boolean(certificate.snapshot?.farm_name),
      }, true, history));
      printWindow.document.close();
      printWindow.focus();
      window.setTimeout(() => printWindow.print(), 250);
    } catch (error) { toast.error(error.message); }
  }

  return (
    <div className="min-h-screen bg-[#f7f3e7]">
      <Navigation />
      <PriceTicker />
      <section className="mx-auto max-w-6xl px-6 py-16">
        <div className="mb-8 flex flex-col gap-4 rounded-3xl bg-white p-6 shadow-lg md:flex-row md:items-center md:justify-between">
          <div className="flex items-center gap-4">
            <div className="h-20 w-20 overflow-hidden rounded-full bg-[#e7eddc]">
              {profile?.profile_image_url ? (
                <img src={profile.profile_image_url} alt={profile.full_name} className="h-full w-full object-cover" />
              ) : (
                <div className="flex h-full w-full items-center justify-center text-2xl font-bold text-[#0f5132]">
                  {(profile?.full_name || "S").charAt(0).toUpperCase()}
                </div>
              )}
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[#b6863a]">Customer Dashboard</p>
              <h1 className="text-3xl font-bold text-[#0f5132]">{profile?.full_name}</h1>
              <p className="text-sm text-stone-600">{profile?.email}</p>
            </div>
          </div>
          <div className="flex gap-3">
            <Link to="/products">
              <Button variant="outline">Keep Shopping</Button>
            </Link>
            <Button variant="outline" className="gap-2" onClick={logout}>
              <LogOut className="h-4 w-4" />
              Logout
            </Button>
          </div>
        </div>

        <div className="grid gap-6 lg:grid-cols-[1fr,1fr]">
          <Card className="border-stone-200 shadow-md">
            <CardHeader>
              <CardTitle className="text-[#0f5132]">Profile</CardTitle>
              <CardDescription>Keep your farm contact details current so Dominic can serve you quickly.</CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-4" onSubmit={handleSaveProfile}>
                <Input value={form.full_name} onChange={(event) => setForm((current) => ({ ...current, full_name: event.target.value }))} />
                <Input value={form.phone} onChange={(event) => setForm((current) => ({ ...current, phone: event.target.value }))} placeholder="Phone" />
                <Textarea rows={3} value={form.address} onChange={(event) => setForm((current) => ({ ...current, address: event.target.value }))} placeholder="Address" />
                <Textarea rows={3} value={form.notes} onChange={(event) => setForm((current) => ({ ...current, notes: event.target.value }))} placeholder="Customer notes or preferences" />
                <label className="block rounded-2xl border border-dashed border-stone-300 p-4 text-sm text-stone-600">
                  <span className="mb-2 inline-flex items-center gap-2 font-medium text-[#0f5132]">
                    <UploadCloud className="h-4 w-4" />
                    Upload profile photo
                  </span>
                  <input type="file" accept="image/*" className="mt-2 block w-full" onChange={handlePhotoUpload} />
                </label>
                <Button type="submit" disabled={saving} className="w-full bg-[#0f5132] hover:bg-[#0a3c24]">
                  {saving ? "Saving..." : "Save Profile"}
                </Button>
              </form>
            </CardContent>
          </Card>

          <div className="space-y-6">
            <Card className="border-stone-200 shadow-md">
              <CardHeader>
                <CardTitle className="text-[#0f5132]">Active orders</CardTitle>
                <CardDescription>Orders still moving through the farm workflow.</CardDescription>
              </CardHeader>
              <CardContent>
                {loadingOrders ? (
                  <div className="text-sm text-stone-600">Loading orders...</div>
                ) : activeOrders.length === 0 ? (
                  <Alert>
                    <AlertDescription>No active orders right now.</AlertDescription>
                  </Alert>
                ) : (
                  <div className="space-y-3">
                    {activeOrders.map((order) => (
                      <OrderCard key={order.id} order={order} onOpenInvoice={openInvoice} />
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card className="border-stone-200 shadow-md">
              <CardHeader>
                <CardTitle className="text-[#0f5132]">Past orders</CardTitle>
                <CardDescription>Finished or cancelled orders stay here for your records.</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="space-y-3">
                  {orders.filter((order) => ["completed", "cancelled"].includes(order.status)).map((order) => (
                    <OrderCard key={order.id} order={order} onOpenInvoice={openInvoice} />
                  ))}
                  {!loadingOrders && orders.filter((order) => ["completed", "cancelled"].includes(order.status)).length === 0 && (
                    <Alert>
                      <AlertDescription>No completed orders yet.</AlertDescription>
                    </Alert>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
        <Card className="mt-6 border-stone-200 shadow-md">
          <CardHeader>
            <CardTitle className="text-[#0f5132]">Certificate library and lifetime ownership</CardTitle>
            <CardDescription>Paid certificates appear after the payment provider confirms payment. Demo certificates are visibly marked and are not transferable. Transfers are recorded when the recipient accepts.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            {checkoutNotice && <Alert><AlertDescription>{checkoutNotice}</AlertDescription></Alert>}
            {incomingTransfers.map(transfer => <div key={transfer.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-amber-50 p-4">
              <p>{transfer.from_owner_email} offered certificate {transfer.certificate} to {profile?.email}.</p>
              <Button onClick={() => acceptTransfer(transfer.id)} className="bg-[#0f5132]">Accept transfer</Button>
            </div>)}
            {certificates.length === 0 ? <Alert><AlertDescription>No certificates are linked to this account yet. <Link className="underline" to="/certificates">Browse certificate designs</Link>.</AlertDescription></Alert> : certificates.map(cert => <div key={cert.certificate} className="rounded-xl bg-stone-50 p-4">
              <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="font-semibold text-[#0f5132]">{cert.certificate}{cert.demo && <span className="ml-2 rounded bg-amber-100 px-2 py-1 text-xs text-amber-900">DEMO · NOT PAID</span>}</p><p>{cert.snapshot?.name} · {cert.snapshot?.tag}</p><p className="text-sm text-stone-600">{cert.design} · issued {new Date(cert.issued).toLocaleDateString()}</p></div><div className="flex gap-4"><Link className="underline text-[#0f5132]" to={`/certificates?serial=${encodeURIComponent(cert.certificate)}`}>Verify / view</Link><button type="button" className="underline text-[#0f5132]" onClick={() => printCertificate(cert)}>Print / Save PDF</button></div></div>
              <ol className="mt-3 space-y-1 text-sm text-stone-600">{(ownershipHistory[cert.certificate] || []).map(event => <li key={event.id}>{new Date(event.recorded_at).toLocaleDateString()}: {event.source === "certificate_issued" ? `Certificate issued to ${event.to_owner}` : event.source === "verified_paid_regeneration" ? `Signed certificate regenerated from ${event.previous_certificate}` : `${event.from_owner} → ${event.to_owner}`} · {event.signature_status === "verified" ? "signed and verified" : event.signature_status === "legacy_unsigned" ? "legacy unsigned entry" : "signature unavailable"}</li>)}</ol>
              {!cert.demo && <div className="mt-4 flex flex-wrap gap-2"><Input type="email" value={recipientEmails[cert.certificate] || ""} onChange={event => setRecipientEmails(current => ({ ...current, [cert.certificate]: event.target.value }))} placeholder="New owner's customer account email" className="max-w-md"/><Button variant="outline" onClick={() => requestTransfer(cert.certificate)}>Pay $10 and request transfer</Button><Button variant="outline" onClick={() => regenerateCertificate(cert.certificate)}>Regenerate signed certificate · $10</Button></div>}
            </div>)}
          </CardContent>
        </Card>
      </section>
      <Footer />
    </div>
  );
}

function OrderCard({ order, onOpenInvoice }) {
  return (
    <div className="rounded-2xl bg-stone-50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="font-semibold text-[#0f5132]">Order #{order.id.slice(-8)}</p>
          <p className="text-sm text-stone-600">{new Date(order.created_at).toLocaleString()}</p>
        </div>
        <Badge className="bg-[#e7eddc] text-[#0f5132]">{order.status}</Badge>
      </div>
      <div className="mt-3 text-sm text-stone-600">
        {order.order_items?.map((item, index) => (
          <p key={`${order.id}-${index}`}>
            {item.quantity} x {item.product_name || item.product_id}
          </p>
        ))}
      </div>
      <div className="mt-3 flex items-center justify-between">
        <span className="font-semibold text-[#8f6428]">${Number(order.total_amount || 0).toFixed(2)}</span>
        <Button variant="outline" size="sm" className="gap-2" onClick={() => onOpenInvoice(order.id)}>
          <Download className="h-4 w-4" />
          Invoice
        </Button>
      </div>
    </div>
  );
}

export default CustomerDashboardPage;
