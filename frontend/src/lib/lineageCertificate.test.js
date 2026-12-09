import { certificateDocument, DESIGNS, DESIGN_NAMES } from "./lineageCertificate";

describe("canonical lineage certificate renderer", () => {
  test("all ten named designs render and preserve a draft watermark", () => {
    expect(DESIGNS).toHaveLength(10);
    expect(new Set(DESIGNS).size).toBe(10);
    DESIGNS.forEach(design => {
      expect(DESIGN_NAMES[design]).toBeTruthy();
      const html = certificateDocument(design, { name: "<script>alert(1)</script>", tag: "TEST" }, false);
      expect(html).toContain('class="cert '+design+'"');
      expect(html).toContain("SPECIMEN · NOT ISSUED");
      expect(html).toContain("&lt;script&gt;");
      expect(html).not.toContain("<script>alert(1)</script>");
    });
  });
  test("issued records show their hash and local CertSig identity", () => {
    const html = certificateDocument("heritage", { name:"Animal", certificate:"SRF-LIN-TEST", hash:"abcd", certsig:{algorithm:"Ed25519",key_id:"key-123",signature:"signed-data"} }, true);
    expect(html).toContain("SRF-LIN-TEST");
    expect(html).toContain("Record SHA-256: abcd");
    expect(html).toContain("CertSig Ed25519");
    expect(html).toContain("FARM RECORD · CERTSIG SIGNED");
  });
  test("commercial previews use breeder identity and include six transfer entries on a two-sided print", () => {
    const html = certificateDocument("heritage", {
      commercial:true, breeder_name:"A Breeder", farm_name:"Prairie Wind Sheep", farm_logo:"data:image/png;base64,AA==",
      name:"Prairie Ewe", tag:"PW-104", animal_type:"Sheep", breed:"Katahdin", owner:"A Breeder",
    }, false, []);
    expect(html).toContain("Prairie Wind Sheep");
    expect(html).toContain("A Breeder");
    expect(html).toContain("data:image/png;base64,AA==");
    expect(html).not.toContain("Shiloh Ridge Farm");
    expect(html).toContain("Certificate of Lineage · Ownership Transfers");
    expect(html.match(/class="transfer-slot"/g)).toHaveLength(6);
    expect(html).not.toContain("Lifetime ownership record");
  });
  test("ownership ledger export is a second printable page", () => {
    const html = certificateDocument("heritage", { name:"Animal", certificate:"SRF-OWN-TEST" }, true, [{recorded_at:"2026-12-09T12:00:00Z",from_owner:"Farm",to_owner:"Customer",source:"verified Stripe purchase"}]);
    expect(html).toContain("Lifetime ownership record");
    expect(html).toContain("Farm → Customer");
    expect(html).toContain("page-break-before:always");
  });
  test("unknown templates fail closed", () => {
    expect(() => certificateDocument("unknown", {})).toThrow("Unknown design");
  });
});
