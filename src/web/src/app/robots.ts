import type { MetadataRoute } from "next";
import { robotsFile } from "@/lib/seo";

/** /robots.txt. Made when asked, so it names the SITE_URL the server runs with, not the build's. */
export const dynamic = "force-dynamic";

export default function robots(): MetadataRoute.Robots {
  return robotsFile();
}
