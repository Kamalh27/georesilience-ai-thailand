"use client";

import { useMutation } from "@tanstack/react-query";
import {
  Camera,
  CheckCircle2,
  Crosshair,
  Film,
  Loader2,
  MapPin,
  Phone,
  ShieldCheck,
  Waves,
  X,
} from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { WATER, WATER_LABEL, crowdApi, type Water } from "@/lib/crowd";
import { cn } from "@/lib/utils";

const PickMap = dynamic(
  () => import("@/components/report/pick-map").then((m) => m.PickMap),
  {
    ssr: false,
    loading: () => <div className="h-full animate-pulse bg-muted" />,
  },
);

const MAX_FILES = 4;
const T = {
  th: {
    title: "แจ้งสถานการณ์น้ำท่วม",
    sub: "ข้อมูลของคุณช่วยตรวจสอบแผนที่น้ำท่วมจากดาวเทียม ไม่ต้องระบุชื่อหรือเบอร์โทร",
    safety: "อย่าเสี่ยงอันตรายเพื่อถ่ายภาพ กรณีฉุกเฉินโทร 1784 (ปภ.) หรือ 191",
    where: "1. ที่ไหน",
    whereHint: "แตะบนแผนที่ หรือใช้ตำแหน่งปัจจุบัน ลากหมุดเพื่อปรับ",
    gps: "ใช้ตำแหน่งของฉัน",
    gpsFail: "ไม่สามารถอ่านตำแหน่งได้ กรุณาแตะบนแผนที่",
    when: "2. เมื่อไร",
    level: "3. ระดับน้ำ",
    media: "4. ภาพถ่ายหรือวิดีโอ (ไม่บังคับ)",
    mediaHint:
      "สูงสุด 4 ไฟล์ ภาพ JPEG/PNG/WebP ไม่เกิน 15 MB วิดีโอไม่เกิน 60 วินาที ระบบจะลบข้อมูลตำแหน่งและกล้องในไฟล์ออก",
    add: "เพิ่มภาพ / วิดีโอ",
    desc: "5. รายละเอียด (ไม่บังคับ)",
    descPh: "เช่น น้ำท่วมถนนหน้าตลาด รถเล็กผ่านไม่ได้",
    consent:
      "ข้าพเจ้าถ่ายภาพ/วิดีโอนี้เองหรือมีสิทธิ์เผยแพร่ ไม่มีใบหน้าบุคคลในระยะใกล้หรือข้อมูลส่วนตัว และยินยอมให้ใช้ข้อมูลนี้ภายใต้สัญญาอนุญาต CC BY 4.0 เพื่อตรวจสอบแผนที่น้ำท่วม รายงานจะแสดงต่อสาธารณะหลังเจ้าหน้าที่ตรวจสอบแล้วเท่านั้น",
    training: "ยินยอมให้ใช้รายงานนี้ (ตำแหน่ง เวลา ระดับน้ำ) เพื่อปรับปรุงแบบจำลอง AI ด้วย",
    send: "ส่งรายงาน",
    need: "กรุณาเลือกตำแหน่ง ระดับน้ำ และยอมรับเงื่อนไข",
    thanks: "ขอบคุณ ได้รับรายงานแล้ว",
    thanksSub: "เจ้าหน้าที่จะตรวจสอบก่อนนำไปใช้ หมายเลขรายงาน",
    another: "แจ้งอีกครั้ง",
  },
  en: {
    title: "Report flooding",
    sub: "Your report helps check the satellite flood maps. No name or phone number needed.",
    safety:
      "Do not put yourself at risk to take photos. In an emergency call 1784 (DDPM) or 191.",
    where: "1. Where",
    whereHint:
      "Tap the map or use your current location. Drag the pin to adjust.",
    gps: "Use my location",
    gpsFail: "Could not read your location. Please tap the map.",
    when: "2. When",
    level: "3. Water level",
    media: "4. Photos or video (optional)",
    mediaHint:
      "Up to 4 files. Photos JPEG/PNG/WebP up to 15 MB, videos up to 60 seconds. Location and camera data are removed from the files.",
    add: "Add photo / video",
    desc: "5. Details (optional)",
    descPh: "e.g. road in front of the market flooded, small cars cannot pass",
    consent:
      "I took these photos/videos or have the right to share them. They show no close-up faces or personal details. I agree they may be used under CC BY 4.0 to check flood maps. Reports are shown publicly only after review.",
    training:
      "Also use this report (place, time, water level) to improve the AI model.",
    send: "Send report",
    need: "Please choose a location and water level, and accept the terms.",
    thanks: "Thank you, report received",
    thanksSub: "An officer reviews it before it is used. Report number",
    another: "Report again",
  },
};

function localNow(): string {
  const d = new Date();
  d.setSeconds(0, 0);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}

export function ReportForm() {
  const [lang, setLang] = useState<"th" | "en">("th");
  const t = T[lang];
  const [point, setPoint] = useState<{ lat: number; lon: number } | null>(null);
  const [locSource, setLocSource] = useState<"gps" | "map">("map");
  const [accuracy, setAccuracy] = useState<number | null>(null);
  const [gpsBusy, setGpsBusy] = useState(false);
  const [gpsError, setGpsError] = useState(false);
  const [when, setWhen] = useState(localNow);
  const [water, setWater] = useState<Water | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [desc, setDesc] = useState("");
  const [consent, setConsent] = useState(false);
  const [training, setTraining] = useState(false); // opt-in, never pre-ticked (PDPA)

  const previews = useMemo(
    () => files.map((f) => ({ f, url: URL.createObjectURL(f) })),
    [files],
  );
  useEffect(
    () => () => previews.forEach((p) => URL.revokeObjectURL(p.url)),
    [previews],
  );

  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      fd.set("lat", String(point!.lat));
      fd.set("lon", String(point!.lon));
      fd.set("observed_at", new Date(when).toISOString());
      fd.set("water", water!);
      fd.set("consent", "true");
      fd.set("training_ok", String(training));
      fd.set("location_source", locSource);
      if (accuracy != null) fd.set("accuracy_m", String(Math.round(accuracy)));
      if (desc.trim()) fd.set("description", desc.trim());
      fd.set("lang", lang);
      files.forEach((f) => fd.append("files", f));
      return crowdApi.submit(fd);
    },
  });

  const gps = () => {
    setGpsBusy(true);
    setGpsError(false);
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setPoint({
          lat: +p.coords.latitude.toFixed(6),
          lon: +p.coords.longitude.toFixed(6),
        });
        setAccuracy(p.coords.accuracy);
        setLocSource("gps");
        setGpsBusy(false);
      },
      () => {
        setGpsError(true);
        setGpsBusy(false);
      },
      { enableHighAccuracy: true, timeout: 15000 },
    );
  };

  const ready = !!point && !!water && consent;

  if (send.isSuccess)
    return (
      <Shell lang={lang} setLang={setLang} t={t}>
        <div className="flex flex-col items-center gap-3 rounded-xl border p-8 text-center">
          <CheckCircle2 className="size-10 text-emerald-600" />
          <div
            className={cn(
              "text-lg font-semibold",
              lang === "th" && "font-thai",
            )}
          >
            {t.thanks}
          </div>
          <p
            className={cn(
              "text-sm text-muted-foreground",
              lang === "th" && "font-thai",
            )}
          >
            {t.thanksSub} <b className="text-foreground">#{send.data.id}</b> ·{" "}
            {send.data.district}
          </p>
          <Button
            onClick={() => {
              send.reset();
              setFiles([]);
              setDesc("");
              setWater(null);
              setWhen(localNow());
            }}
          >
            {t.another}
          </Button>
        </div>
      </Shell>
    );

  return (
    <Shell lang={lang} setLang={setLang} t={t}>
      <section className="space-y-2">
        <h2 className="text-sm font-semibold">{t.where}</h2>
        <p className="text-xs text-muted-foreground">{t.whereHint}</p>
        <div className="h-72 overflow-hidden rounded-xl border">
          <PickMap
            point={point}
            onPick={(p) => {
              setPoint(p);
              setLocSource("map");
              setAccuracy(null);
            }}
          />
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={gps}
            disabled={gpsBusy}
          >
            {gpsBusy ? <Loader2 className="animate-spin" /> : <Crosshair />}{" "}
            {t.gps}
          </Button>
          {point && (
            <span className="flex items-center gap-1 text-muted-foreground tabular-nums">
              <MapPin className="size-3.5" />
              {point.lat.toFixed(5)}, {point.lon.toFixed(5)}
              {accuracy != null && ` · ±${Math.round(accuracy)} m`}
            </span>
          )}
          {gpsError && <span className="text-destructive">{t.gpsFail}</span>}
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold">{t.when}</h2>
        <Input
          type="datetime-local"
          value={when}
          max={localNow()}
          onChange={(e) => setWhen(e.target.value)}
          className="w-auto"
        />
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold">{t.level}</h2>
        <div className="grid grid-cols-3 gap-2">
          {WATER.map((w) => (
            <button
              key={w}
              type="button"
              onClick={() => setWater(w)}
              aria-pressed={water === w}
              className={cn(
                "flex flex-col items-center gap-1 rounded-lg border p-2 text-xs transition-colors",
                water === w
                  ? "border-primary bg-primary/10 ring-1 ring-primary"
                  : "hover:bg-muted/60",
              )}
            >
              <WaterGlyph level={w} />
              <span className={cn("font-medium", lang === "th" && "font-thai")}>
                {WATER_LABEL[w][lang]}
              </span>
              <span className="text-[10px] text-muted-foreground">
                {WATER_LABEL[w].hint}
              </span>
            </button>
          ))}
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold">{t.media}</h2>
        <p className="text-xs text-muted-foreground">{t.mediaHint}</p>
        <div className="flex flex-wrap gap-2">
          {previews.map(({ f, url }, i) => (
            <div
              key={url}
              className="relative size-20 overflow-hidden rounded-lg border bg-muted"
            >
              {f.type.startsWith("video/") ? (
                <div className="flex h-full flex-col items-center justify-center gap-1 text-[10px] text-muted-foreground">
                  <Film className="size-5" />
                  {Math.round(f.size / 1e6)} MB
                </div>
              ) : (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={url} alt="" className="size-full object-cover" />
              )}
              <button
                type="button"
                aria-label="Remove"
                onClick={() => setFiles(files.filter((_, j) => j !== i))}
                className="absolute top-1 right-1 rounded-full bg-black/60 p-0.5 text-white"
              >
                <X className="size-3" />
              </button>
            </div>
          ))}
          {files.length < MAX_FILES && (
            <label className="flex size-20 cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border border-dashed text-center text-[10px] text-muted-foreground hover:bg-muted/60">
              <Camera className="size-5" />
              <span className={cn(lang === "th" && "font-thai")}>{t.add}</span>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp,video/*"
                multiple
                className="sr-only"
                onChange={(e) => {
                  setFiles(
                    [...files, ...Array.from(e.target.files ?? [])].slice(
                      0,
                      MAX_FILES,
                    ),
                  );
                  e.target.value = "";
                }}
              />
            </label>
          )}
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold">{t.desc}</h2>
        <textarea
          value={desc}
          onChange={(e) => setDesc(e.target.value)}
          maxLength={1000}
          rows={3}
          placeholder={t.descPh}
          className={cn(
            "w-full rounded-lg border bg-transparent px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
            lang === "th" && "font-thai",
          )}
        />
      </section>

      <section
        className={cn(
          "space-y-2 rounded-xl border bg-muted/30 p-3 text-xs leading-relaxed",
          lang === "th" && "font-thai",
        )}
      >
        <label className="flex gap-2">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5 size-4 shrink-0"
          />
          <span>{t.consent}</span>
        </label>
        <label className="flex gap-2">
          <input
            type="checkbox"
            checked={training}
            onChange={(e) => setTraining(e.target.checked)}
            className="mt-0.5 size-4 shrink-0"
          />
          <span>{t.training}</span>
        </label>
      </section>

      {send.isError && (
        <p className="text-sm text-destructive">{send.error.message}</p>
      )}
      <Button
        size="lg"
        className="w-full"
        disabled={!ready || send.isPending}
        onClick={() => send.mutate()}
      >
        {send.isPending ? <Loader2 className="animate-spin" /> : <Waves />}{" "}
        {t.send}
      </Button>
      {!ready && (
        <p
          className={cn(
            "text-center text-xs text-muted-foreground",
            lang === "th" && "font-thai",
          )}
        >
          {t.need}
        </p>
      )}
    </Shell>
  );
}

function Shell({
  lang,
  setLang,
  t,
  children,
}: {
  lang: "th" | "en";
  setLang: (l: "th" | "en") => void;
  t: (typeof T)["th"];
  children: React.ReactNode;
}) {
  return (
    <div className="mx-auto max-w-xl space-y-5 px-4 py-6">
      <div className="flex items-start gap-3">
        <Link
          href="/"
          className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground"
        >
          <Waves className="size-5" />
        </Link>
        <div className="min-w-0 flex-1">
          <h1
            className={cn(
              "text-lg font-semibold",
              lang === "th" && "font-thai",
            )}
          >
            {t.title}
          </h1>
          <p
            className={cn(
              "text-xs text-muted-foreground",
              lang === "th" && "font-thai",
            )}
          >
            {t.sub}
          </p>
        </div>
        <ToggleGroup
          value={[lang]}
          onValueChange={(v) => v[0] && setLang(v[0] as "th" | "en")}
          size="sm"
          variant="outline"
        >
          <ToggleGroupItem value="th" className="font-thai text-xs">
            ไทย
          </ToggleGroupItem>
          <ToggleGroupItem value="en" className="text-xs">
            EN
          </ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div
        className={cn(
          "flex gap-2 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-900",
          lang === "th" && "font-thai",
        )}
      >
        <Phone className="mt-0.5 size-3.5 shrink-0" />
        {t.safety}
      </div>
      {children}
      <p className="flex items-center justify-center gap-1 text-center text-[11px] text-muted-foreground">
        <ShieldCheck className="size-3.5" /> GeoResilience-AI Thailand ·
        anonymous · metadata removed from files
      </p>
    </div>
  );
}

/** Simple person-and-water pictogram so the depth choice does not depend on reading. */
function WaterGlyph({ level }: { level: Water }) {
  const h = {
    none: 0,
    ankle: 4,
    knee: 11,
    waist: 18,
    chest: 24,
    above_head: 34,
    unknown: 0,
  }[level];
  return (
    <svg viewBox="0 0 24 34" className="h-9 w-6" aria-hidden>
      <circle
        cx="12"
        cy="5"
        r="3.2"
        fill="currentColor"
        className="text-foreground/70"
      />
      <path
        d="M12 9v12M12 21l-4 11M12 21l4 11M12 12l-5 6M12 12l5 6"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        className="text-foreground/70"
        fill="none"
      />
      {h > 0 && (
        <rect
          x="0"
          y={34 - h}
          width="24"
          height={h}
          fill="#3b82f6"
          opacity="0.55"
        />
      )}
      {level === "none" && (
        <path d="M2 33h20" stroke="#16a34a" strokeWidth="2" />
      )}
    </svg>
  );
}
