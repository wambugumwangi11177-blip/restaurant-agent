import { describe, expect, it } from "vitest";
import { PRODUCT_NAME, PRODUCT_TAGLINE } from "@/lib/brand";

describe("brand copy", () => {
  it("is tenant-neutral", () => {
    expect(PRODUCT_NAME).toBe("LEVIII");
    expect(PRODUCT_TAGLINE.toLowerCase()).not.toContain("eleven");
  });
});