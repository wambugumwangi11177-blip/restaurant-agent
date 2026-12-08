import { NextResponse } from "next/server";
import release from "@/lib/leviii-store-version.json";

import { androidReleaseForRequest } from "@/lib/androidRelease";

export const dynamic = "force-dynamic";

export function GET(request: Request) {
  return NextResponse.json(
    { ...release, android: androidReleaseForRequest(request) },
    { headers: { "Cache-Control": "no-store" } },
  );
}
