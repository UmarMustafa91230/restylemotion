import { NextRequest, NextResponse } from "next/server";

const FASTAPI_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function POST(req: NextRequest) {
  try {
    const formData = await req.formData();

    // FastAPI ko forward karo
    const response = await fetch(`${FASTAPI_URL}/api/preprocess`, {
      method: "POST",
      body: formData,
    });

    const text = await response.text();
    
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      console.error("[route] Invalid JSON from FastAPI:", text.slice(0, 200));
      return NextResponse.json(
        { success: false, error: "Invalid response from FastAPI" },
        { status: 502 }
      );
    }

    if (!response.ok) {
      return NextResponse.json(
        { success: false, error: data.detail ?? "Processing failed" },
        { status: response.status }
      );
    }

    // FastAPI returns { status: "success", results: {...} }
    // Convert to frontend format
    if (data.status === "success" && data.results) {
      const r = data.results;
      
      const results = [
        {
          step: 1,
          label: "Resized & Normalized",
          url: `data:image/png;base64,${r.resized}`
        },
        {
          step: 2,
          label: "Background Removed",
          url: `data:image/png;base64,${r.no_background}`
        },
        {
          step: 3,
          label: "Face Detected",
          url: `data:image/png;base64,${r.face_detected}`
        },
        {
          step: 4,
          label: "Body Segmented",
          url: `data:image/png;base64,${r.body_segmented}`
        },
        {
          step: 5,
          label: "Color Palette",
          url: `data:image/png;base64,${r.color_palette}`
        },
      ];

      return NextResponse.json({
        success: true,
        results,
        colors: r.colors,
        face_count: r.face_count
      });
    }

    return NextResponse.json(
      { success: false, error: "Unexpected response format" },
      { status: 500 }
    );

  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : "Unknown error";
    console.error("[route] Error:", message);
    return NextResponse.json(
      { success: false, error: `Could not reach FastAPI: ${message}` },
      { status: 502 }
    );
  }
}