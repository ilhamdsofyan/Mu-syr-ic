import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { convertFileSrc } from "@tauri-apps/api/core";
import { Button } from "../../components/ui/Button";
import { Icon } from "../../components/ui/Icon";
import { useI18n } from "../../lib/i18n";
import { activeLineIndex, lrcOffsetSeconds, parseLrc, type LyricLine } from "../../lib/lrc";
import { request } from "../../lib/sidecar";
import { isLyrics, type Lyrics } from "../../lib/types";
import { usePlayer, usePlayerTime } from "./PlayerProvider";

type LyricsLoad = { state: "loading" } | { state: "error"; message: string } | { state: "ok"; data: Lyrics };

const MANUAL_SCROLL_PAUSE_MS = 4000;
const LAST_LINE_SECONDS = 5;
const LEAD_SECONDS = 0.15; // light a line a hair early; LRC stamps tend to lag the voice
const OFFSET_STEP_MS = 100;
const OFFSET_LIMIT_MS = 5000;
const OFFSET_STORAGE_KEY = "musyric.lyricOffset.v1";

const reducedMotion = (): boolean => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function readOffsets(): Record<string, number> {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(OFFSET_STORAGE_KEY) ?? "{}");
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return {};
    return Object.fromEntries(Object.entries(parsed).filter((e): e is [string, number] => typeof e[1] === "number"));
  } catch {
    return {};
  }
}

/** The user's timing nudge for one song, in milliseconds (positive = lyrics sooner), remembered per file. */
function useLyricOffset(path: string): [number, (ms: number) => void] {
  const [ms, setMs] = useState(() => readOffsets()[path] ?? 0);
  const set = useCallback((value: number) => {
    const next = Math.round(Math.min(Math.max(value, -OFFSET_LIMIT_MS), OFFSET_LIMIT_MS) / OFFSET_STEP_MS) * OFFSET_STEP_MS;
    setMs(next);
    try {
      const all = readOffsets();
      if (next === 0) delete all[path];
      else all[path] = next;
      window.localStorage.setItem(OFFSET_STORAGE_KEY, JSON.stringify(all));
    } catch {
      // not remembered; still applied while the song is open
    }
  }, [path]);
  return [ms, set];
}

/**
 * The line being sung: its text fills from dim to bright, left to right, in step with the audio.
 * Painted every frame from the audio clock straight into a CSS variable, so the wipe is smooth
 * without re-rendering React 60 times a second. The first paint happens before the browser draws,
 * so a new line never flashes at the wrong fill.
 */
function SungLine({ line, end, shift, pausedAt }: { line: LyricLine; end: number; shift: number; pausedAt: number }) {
  const { getTime, playing } = usePlayer();
  const ref = useRef<HTMLSpanElement>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const span = Math.max(end - line.time, 0.25);
    const paint = () => {
      const done = reducedMotion() ? 1 : Math.min(Math.max((getTime() + shift - line.time) / span, 0), 1);
      el.style.setProperty("--sung", `${(done * 100).toFixed(2)}%`);
    };
    paint();
    if (!playing) return;
    let frame = 0;
    const loop = () => {
      paint();
      frame = requestAnimationFrame(loop);
    };
    frame = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(frame);
  }, [line, end, shift, getTime, playing, pausedAt]);

  return <span ref={ref} className="karaoke">{line.text || "\u266a"}</span>;
}

function formatOffset(ms: number): string {
  const s = (ms / 1000).toFixed(1);
  return ms > 0 ? `+${s}` : s;
}

function SyncedLyrics({ source, path }: { source: string; path: string }) {
  const { t } = useI18n();
  const { seek, getTime, playing } = usePlayer();
  const { time, duration } = usePlayerTime();
  const lines = useMemo(() => parseLrc(source), [source]);
  const fileOffset = useMemo(() => lrcOffsetSeconds(source), [source]);
  const [offsetMs, setOffsetMs] = useLyricOffset(path);
  const shift = LEAD_SECONDS + fileOffset + offsetMs / 1000;
  // While paused, the ~4 Hz time only changes on a seek; that is when the lines must be re-read.
  const pausedAt = playing ? -1 : time;
  const [active, setActive] = useState(() => activeLineIndex(lines, getTime() + shift));
  const listRef = useRef<HTMLOListElement>(null);
  const pausedUntil = useRef(0);

  // The active line follows the audio clock every frame, not the ~4 Hz timeupdate event, so the next
  // line takes over the moment its timestamp passes (the previous one is drawn fully sung at once).
  useEffect(() => {
    const check = () => setActive(activeLineIndex(lines, getTime() + shift));
    check();
    if (!playing) return;
    let frame = 0;
    const loop = () => {
      check();
      frame = requestAnimationFrame(loop);
    };
    frame = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(frame);
  }, [lines, shift, getTime, playing, pausedAt]);

  useEffect(() => {
    if (Date.now() < pausedUntil.current || active < 0) return;
    const el = listRef.current?.children[active];
    if (el instanceof HTMLElement) el.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
  }, [active]);

  if (lines.length === 0) return <p className="muted">{t("np.noTiming")}</p>;

  // Scrolling by hand stops the auto-follow for a moment, so the list doesn't fight the user.
  const pauseFollow = () => { pausedUntil.current = Date.now() + MANUAL_SCROLL_PAUSE_MS; };

  return (
    <>
      <div className="np-sync" role="group" aria-label={t("np.sync")} title={t("np.syncHelp")}>
        <span className="eyebrow">{t("np.sync")}</span>
        <Button variant="ghost" aria-label={t("np.syncLater")} onClick={() => setOffsetMs(offsetMs - OFFSET_STEP_MS)}>{"\u2212"}0.1</Button>
        <span className="num np-sync__value" aria-live="polite">{t("np.syncValue", { v: formatOffset(offsetMs) })}</span>
        <Button variant="ghost" aria-label={t("np.syncEarlier")} onClick={() => setOffsetMs(offsetMs + OFFSET_STEP_MS)}>+0.1</Button>
        {offsetMs !== 0 && <Button variant="ghost" onClick={() => setOffsetMs(0)}>{t("np.syncReset")}</Button>}
      </div>
      <ol ref={listRef} className="np-lyrics" onWheel={pauseFollow} onTouchMove={pauseFollow}>
        {lines.map((l, i) => {
          const next = lines[i + 1];
          const end = next ? next.time : Math.min(l.time + LAST_LINE_SECONDS, duration || l.time + LAST_LINE_SECONDS);
          const state = i === active ? "active" : i < active ? "past" : "future";
          return (
            <li key={`${l.time}-${i}`} className="np-lyrics__line" data-state={state} aria-current={i === active ? "true" : undefined}>
              {/* Seeking to a line lands exactly where that line lights up, offset included. */}
              <Button variant="ghost" onClick={() => seek(Math.max(l.time - shift, 0))}>
                {i === active ? <SungLine line={l} end={end} shift={shift} pausedAt={pausedAt} /> : <span>{l.text || "\u266a"}</span>}
              </Button>
            </li>
          );
        })}
      </ol>
    </>
  );
}

function LyricsPane() {
  const { t, engine } = useI18n();
  const { current } = usePlayer();
  const [load, setLoad] = useState<LyricsLoad>({ state: "loading" });
  const path = current?.path;

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    setLoad({ state: "loading" });
    request("lyrics", { path }, isLyrics)
      .then((data) => !cancelled && setLoad({ state: "ok", data }))
      .catch((err: unknown) => !cancelled && setLoad({ state: "error", message: err instanceof Error ? err.message : String(err) }));
    return () => { cancelled = true; };
  }, [path]);

  if (load.state === "loading") return <p className="muted">{t("np.loadingLyrics")}</p>;
  if (load.state === "error") return <p className="error" role="alert">{engine(load.message)}</p>;
  if (load.data.synced && path) return <SyncedLyrics source={load.data.synced} path={path} />;
  if (load.data.plain) {
    return (
      <div className="np-plain">
        <p className="muted">{t("np.plainNote")}</p>
        <p className="np-plain__text">{load.data.plain}</p>
      </div>
    );
  }
  return <p className="muted">{t("np.noLyrics")}</p>;
}

export function NowPlayingView({ onBack }: { onBack: () => void }) {
  const { t } = useI18n();
  const { current } = usePlayer();

  return (
    <main className="np">
      <div className="np__bar">
        <Button variant="ghost" onClick={onBack}>← {t("np.back")}</Button>
      </div>
      {!current ? (
        <p className="muted np__empty">{t("np.none")}</p>
      ) : (
        <div className="np__layout">
          <section className="np__info" aria-label={t("np.eyebrow")}>
            {current.cover ? (
              <img key={current.cover} className="np__cover" src={convertFileSrc(current.cover)} width={420} height={420}
                alt={t("np.coverAlt", { album: current.album })} fetchPriority="high" />
            ) : (
              <span className="np__cover np__cover--empty" aria-hidden="true"><Icon name="note" size={64} /></span>
            )}
            <div className="np__text">
              <p className="eyebrow">{t("np.eyebrow")}</p>
              <h2 className="np__title">{current.title}</h2>
              <p className="muted np__meta">{current.artist} · {current.album}</p>
            </div>
          </section>
          <section className="np__lyrics" aria-label={t("np.lyrics")}>
            <LyricsPane key={current.path} />
          </section>
        </div>
      )}
    </main>
  );
}
