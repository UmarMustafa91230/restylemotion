"use client";
import { useRef, useState } from "react";
import { Upload } from "lucide-react";
import Image from "next/image";

interface DropZoneProps {
  label: string;
  onFile: (file: File) => void;
  preview?: string | null;
}

export default function DropZone({ label, onFile, preview }: DropZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const handle = (file: File) => { if (file.type.startsWith("image/")) onFile(file); };

  return (
    <div
      onClick={() => inputRef.current?.click()}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => { e.preventDefault(); setDragging(false); const f = e.dataTransfer.files[0]; if (f) handle(f); }}
      className={`relative rounded-lg border-2 border-dashed cursor-pointer transition-all overflow-hidden ${preview ? "h-44" : "h-32"}`}
      style={{
        borderColor: dragging ? "var(--accent)" : "var(--input-border)",
        background: dragging ? "var(--accent-light)" : "var(--input-bg)",
      }}
    >
      <input ref={inputRef} type="file" accept="image/*" className="hidden"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) handle(f); }} />
      {preview ? (
        <>
          <Image src={preview} alt={label} fill className="object-cover" />
          <div className="absolute inset-0 bg-black/30 flex items-center justify-center opacity-0 hover:opacity-100 transition-opacity">
            <span className="text-white text-xs font-medium bg-black/50 px-2 py-1 rounded">Click to change</span>
          </div>
        </>
      ) : (
        <div className="flex flex-col items-center justify-center h-full gap-1.5" style={{ color: "var(--text-3)" }}>
          <Upload size={20} style={{ color: "var(--accent)" }} />
          <span className="text-sm font-medium">{label}</span>
          <span className="text-xs">Drag & drop or click</span>
        </div>
      )}
    </div>
  );
}
