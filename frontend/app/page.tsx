"use client";
import { motion } from "framer-motion";
import Link from "next/link";
import { Shirt, Clapperboard, Mic2, Upload, Wand2, Download, ArrowRight, Sparkles, User, Play } from "lucide-react";

const features = [
  {
    icon: Shirt,
    title: "Virtual try-on",
    desc: "Upload a person and a garment. The AI dresses the person in that outfit and keeps the face and body the same.",
  },
  {
    icon: Clapperboard,
    title: "Five-scene advertisement",
    desc: "Describe the action in one sentence. Five short clips are generated and joined into one advertisement of about 25 seconds.",
  },
  {
    icon: Mic2,
    title: "Voice-over in English or Urdu",
    desc: "Type a script and it is spoken over your video. Add your own background music if you like.",
  },
];

const steps = [
  { icon: Upload,   step: "01", title: "Upload", desc: "A full-body photo of the person and a photo of the garment." },
  { icon: Wand2,    step: "02", title: "Describe", desc: "Pick a background and say what the character should do." },
  { icon: Download, step: "03", title: "Download", desc: "Watch each clip as it finishes, then download the final video." },
];

const stats = [
  { value: "5", label: "clips per advertisement" },
  { value: "~25 s", label: "final video" },
  { value: "2", label: "voice languages" },
];

const fadeUp = {
  hidden: { opacity: 0, y: 24 },
  show: (i: number) => ({ opacity: 1, y: 0, transition: { delay: i * 0.1, duration: 0.5, ease: [0.22, 1, 0.36, 1] } }),
};

/* The product in one picture: a person and a garment go in, five clips come out as one video.
   Drawn with plain shapes; no stock photos pretending to be results. */
function PipelineVisual() {
  const frames = [0, 1, 2, 3, 4];
  return (
    <div className="relative mx-auto w-full max-w-md" aria-hidden="true">
      <div className="absolute -inset-6 rounded-[2rem] bg-grad opacity-20 blur-3xl" />
      <div className="card relative p-5 sm:p-6" style={{ boxShadow: "var(--shadow-md)" }}>
        {/* inputs */}
        <div className="flex items-center gap-3">
          {[{ icon: User, label: "Person" }, { icon: Shirt, label: "Garment" }].map((x, i) => (
            <motion.div key={x.label} initial={{ opacity: 0, x: -16 }} animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 0.3 + i * 0.12, duration: 0.45 }}
              className="flex-1 rounded-xl border px-3 py-3 flex items-center gap-2.5"
              style={{ background: "var(--input-bg)", borderColor: "var(--card-border)" }}>
              <span className="w-8 h-8 rounded-lg flex items-center justify-center" style={{ background: "var(--accent-light)" }}>
                <x.icon size={16} style={{ color: "var(--accent)" }} />
              </span>
              <span className="text-sm font-semibold" style={{ color: "var(--text)" }}>{x.label}</span>
            </motion.div>
          ))}
        </div>

        {/* connector */}
        <div className="flex justify-center my-3">
          <motion.div initial={{ scaleY: 0 }} animate={{ scaleY: 1 }} transition={{ delay: 0.65, duration: 0.35 }}
            className="w-px h-7 origin-top" style={{ background: "var(--accent)" }} />
        </div>

        {/* five clips */}
        <div className="grid grid-cols-5 gap-1.5">
          {frames.map((i) => (
            <motion.div key={i} initial={{ opacity: 0, y: 14, scale: 0.9 }} animate={{ opacity: 1, y: 0, scale: 1 }}
              transition={{ delay: 0.85 + i * 0.12, duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
              className="relative aspect-[3/4] rounded-lg overflow-hidden bg-grad animate-pan"
              style={{ animationDelay: `${i * -1.1}s` }}>
              <div className="absolute inset-0 bg-black/10" />
              <span className="absolute top-1 left-1.5 text-[10px] font-bold text-white/90">{i + 1}</span>
              <Play size={12} className="absolute bottom-1.5 right-1.5 text-white/90" fill="currentColor" />
            </motion.div>
          ))}
        </div>
        <p className="text-[11px] mt-1.5 text-center" style={{ color: "var(--text-3)" }}>5 clips × 5 seconds</p>

        {/* final video bar */}
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.6, duration: 0.45 }}
          className="mt-4 rounded-xl border px-3 py-3" style={{ borderColor: "var(--card-border)" }}>
          <div className="flex items-center justify-between text-xs font-semibold mb-2" style={{ color: "var(--text)" }}>
            <span className="flex items-center gap-1.5"><Clapperboard size={14} style={{ color: "var(--accent)" }} /> Final advertisement</span>
            <span style={{ color: "var(--text-3)" }}>~25 s</span>
          </div>
          <div className="h-1.5 rounded-full overflow-hidden" style={{ background: "var(--input-bg)" }}>
            <motion.div className="h-full rounded-full progress-fill" initial={{ width: "0%" }} animate={{ width: "100%" }}
              transition={{ delay: 1.9, duration: 2.2, ease: "easeInOut" }} />
          </div>
        </motion.div>
      </div>
    </div>
  );
}

export default function HomePage() {
  return (
    <div className="pt-16 overflow-hidden">
      {/* Hero */}
      <section className="px-6 pt-14 pb-16 sm:pt-20 sm:pb-24">
        <div className="max-w-6xl mx-auto grid lg:grid-cols-[1.1fr_0.9fr] gap-12 items-center">
          <div className="text-center lg:text-left">
            <motion.span initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45 }}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold mb-6 border"
              style={{ background: "var(--accent-light)", color: "var(--accent)", borderColor: "transparent" }}>
              <Sparkles size={13} /> AI try-on and video advertisements
            </motion.span>
            <motion.h1 initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.55, delay: 0.05 }}
              className="text-4xl sm:text-6xl font-extrabold leading-[1.05] mb-5" style={{ color: "var(--text)" }}>
              One photo in.<br />
              <span className="text-gradient animate-pan">A moving advertisement</span> out.
            </motion.h1>
            <motion.p initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.55, delay: 0.12 }}
              className="max-w-xl mx-auto lg:mx-0 mb-8 text-base sm:text-lg leading-relaxed" style={{ color: "var(--text-2)" }}>
              Dress a person in any outfit, place them in a scene and describe what they do.
              ReStyleMotion turns it into a ready-to-share video.
            </motion.p>
            <motion.div initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.55, delay: 0.2 }}
              className="flex flex-col sm:flex-row gap-3 justify-center lg:justify-start">
              <Link href="/ads"
                className="btn-primary px-7 py-3 rounded-xl font-semibold text-base flex items-center gap-2 justify-center">
                Make an advertisement <ArrowRight size={18} />
              </Link>
              <Link href="/studio"
                className="btn-ghost px-7 py-3 rounded-xl font-semibold text-base flex items-center gap-2 justify-center">
                Try on an outfit
              </Link>
            </motion.div>

            <motion.dl initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.6, delay: 0.4 }}
              className="mt-10 grid grid-cols-3 gap-4 max-w-md mx-auto lg:mx-0">
              {stats.map((s) => (
                <div key={s.label} className="text-center lg:text-left">
                  <dt className="sr-only">{s.label}</dt>
                  <dd className="text-2xl font-extrabold font-display" style={{ color: "var(--text)" }}>{s.value}</dd>
                  <dd className="text-xs mt-0.5" style={{ color: "var(--text-3)" }}>{s.label}</dd>
                </div>
              ))}
            </motion.dl>
          </div>

          <motion.div initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.6, delay: 0.15 }}>
            <PipelineVisual />
          </motion.div>
        </div>
      </section>

      {/* Features */}
      <section className="py-16 px-6 max-w-6xl mx-auto">
        <motion.div initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }}
          className="text-center mb-12">
          <h2 className="text-3xl sm:text-4xl font-bold mb-3" style={{ color: "var(--text)" }}>What you can make</h2>
          <p style={{ color: "var(--text-3)" }}>From a single try-on picture to a finished video with voice.</p>
        </motion.div>
        <div className="grid md:grid-cols-3 gap-5">
          {features.map((f, i) => (
            <motion.div key={f.title} custom={i} variants={fadeUp} initial="hidden" whileInView="show" viewport={{ once: true }}
              className="card card-hover p-7 cursor-default group">
              <div className="w-11 h-11 rounded-xl flex items-center justify-center mb-4 transition-all duration-300 group-hover:scale-110 group-hover:bg-grad"
                style={{ background: "var(--accent-light)" }}>
                <f.icon size={20} className="transition-colors duration-300 group-hover:text-white" style={{ color: "var(--accent)" }} />
              </div>
              <h3 className="text-lg font-semibold mb-2" style={{ color: "var(--text)" }}>{f.title}</h3>
              <p className="text-sm leading-relaxed" style={{ color: "var(--text-2)" }}>{f.desc}</p>
            </motion.div>
          ))}
        </div>
      </section>

      {/* How it works */}
      <section className="py-16 px-6 max-w-6xl mx-auto">
        <motion.div initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }}
          className="text-center mb-12">
          <h2 className="text-3xl sm:text-4xl font-bold mb-3" style={{ color: "var(--text)" }}>How it works</h2>
          <p style={{ color: "var(--text-3)" }}>Three steps from photos to video.</p>
        </motion.div>
        <div className="relative grid md:grid-cols-3 gap-8">
          {/* line that joins the three steps */}
          <div className="hidden md:block absolute top-8 left-[16.66%] right-[16.66%] h-px"
            style={{ background: "linear-gradient(90deg, transparent, var(--card-border) 15%, var(--card-border) 85%, transparent)" }} />
          {steps.map((s, i) => (
            <motion.div key={s.step} custom={i} variants={fadeUp} initial="hidden" whileInView="show" viewport={{ once: true }}
              className="relative text-center">
              <div className="relative inline-flex mb-5">
                <div className="w-16 h-16 rounded-2xl card flex items-center justify-center">
                  <s.icon size={24} style={{ color: "var(--accent)" }} />
                </div>
                <span className="absolute -top-2 -right-2 w-6 h-6 rounded-full bg-grad text-[10px] font-bold text-white flex items-center justify-center">
                  {s.step}
                </span>
              </div>
              <h3 className="text-lg font-semibold mb-1" style={{ color: "var(--text)" }}>{s.title}</h3>
              <p className="text-sm max-w-[16rem] mx-auto" style={{ color: "var(--text-3)" }}>{s.desc}</p>
            </motion.div>
          ))}
        </div>
      </section>

      {/* CTA */}
      <section className="py-16 px-6">
        <motion.div initial={{ opacity: 0, scale: 0.97 }} whileInView={{ opacity: 1, scale: 1 }} viewport={{ once: true }}
          className="relative max-w-4xl mx-auto rounded-3xl p-10 sm:p-14 text-center overflow-hidden bg-grad animate-pan">
          <div className="absolute -top-24 -right-16 w-72 h-72 rounded-full bg-white/15 blur-3xl" />
          <div className="absolute -bottom-28 -left-10 w-72 h-72 rounded-full bg-black/15 blur-3xl" />
          <div className="relative">
            <h2 className="text-3xl sm:text-4xl font-extrabold mb-3 text-white">Ready to make your first video?</h2>
            <p className="mb-8 text-white/85">Start with a draft: it is quicker and uses less GPU time.</p>
            <Link href="/ads"
              className="inline-flex items-center gap-2 px-8 py-3 rounded-xl font-semibold text-base bg-white text-[#16132b] transition-transform hover:-translate-y-0.5 hover:shadow-xl">
              Open Ad Studio <ArrowRight size={18} />
            </Link>
          </div>
        </motion.div>
      </section>
    </div>
  );
}
