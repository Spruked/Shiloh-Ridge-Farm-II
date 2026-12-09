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
  test("issued records keep their hash and require a signature", () => {
    const html = certificateDocument("heritage", { name:"Animal", certificate:"SRF-LIN-TEST", hash:"abcd" }, true);
    expect(html).toContain("SRF-LIN-TEST");
    expect(html).toContain("Record SHA-256: abcd");
    expect(html).toContain("FARM RECORD · SIGNATURE REQUIRED");
  });
  test("unknown templates fail closed", () => {
    expect(() => certificateDocument("unknown", {})).toThrow("Unknown design");
  });
});
