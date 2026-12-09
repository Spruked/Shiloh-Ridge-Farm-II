import handbook from "./operatorHandbook.json";
import seoPages from "./seoPages.json";

test("handbook includes substantive procedures and callouts for each module", () => {
  expect(handbook.chapters).toHaveLength(19);
  handbook.chapters.forEach(chapter => {
    expect(chapter.steps).toHaveLength(4);
    expect(chapter.callouts).toHaveLength(3);
    expect(chapter.caution.length).toBeGreaterThan(25);
    expect(chapter.steps.every(step => step.length > 25)).toBe(true);
  });
});
test("private handbook is excluded from public SEO and certificates are included", () => {
  expect(seoPages.pages.some(page => page.path === "/certificates")).toBe(true);
  expect(seoPages.pages.some(page => page.path.startsWith("/admin"))).toBe(false);
});
