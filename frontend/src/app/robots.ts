import type { MetadataRoute } from "next";

/** A restricted staff tool: nothing to index. */
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", disallow: "/" } };
}
