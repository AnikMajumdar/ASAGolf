import type { MetadataRoute } from "next";

/** A sign-in-only club tool: nothing to index. */
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", disallow: "/" } };
}
