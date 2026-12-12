import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Checkbox } from "../../components/ui/Checkbox";
import { TextField } from "../../components/ui/TextField";
import { useI18n, type MessageKey } from "../../lib/i18n";
import type { Track, TrackStage } from "../../lib/types";

export type TrackProgress = { stage: TrackStage; detail: string | null };

const STAGE_KEY: Record<TrackStage, MessageKey> = {
  searching: "stage.searching",
  downloading: "stage.downloading",
  lyrics: "stage.lyrics",
  tagging: "stage.tagging",
  done: "stage.done",
  skipped: "stage.skipped",
  not_found: "stage.not_found",
  failed: "stage.failed",
};

const YOUTUBE_HOSTS = ["www.youtube.com", "youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"];

/** Same rule as the sidecar (which decides); checked here only to answer instantly. */
function isYoutubeLink(raw: string): boolean {
  try {
    const url = new URL(raw.trim());
    return url.protocol === "https:" && YOUTUBE_HOSTS.includes(url.hostname.toLowerCase());
  } catch {
    return false;
  }
}

const formatDuration = (ms: number): string => {
  const s = Math.floor(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

type Props = {
  track: Track;
  number: string;
  checked: boolean;
  progress: TrackProgress | undefined;
  onToggle: (on: boolean) => void;
  onRetry: () => void;
  onLink: (url: string) => Promise<void>;
};

export function TrackRow({ track, number, checked, progress, onToggle, onRetry, onLink }: Props) {
  const { t, engine } = useI18n();
  const [linkOpen, setLinkOpen] = useState(false);
  const [link, setLink] = useState("");
  const [linkError, setLinkError] = useState<string | null>(null);
  const stage = progress?.stage;
  const needsHelp = stage === "not_found" || stage === "failed" || (stage === "done" && progress?.detail);
  const errorId = `link-error-${track.disc_number}-${track.track_number}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!isYoutubeLink(link)) {
      setLinkError(t("err.badLink"));
      return;
    }
    setLinkError(null);
    try {
      await onLink(link.trim());
      setLinkOpen(false);
      setLink("");
    } catch (err) {
      setLinkError(engine(err instanceof Error ? err.message : String(err))); // keep what was typed
    }
  }

  return (
    <li className="track track--stack" data-stage={stage}>
      <div className="track__line">
        <Checkbox checked={checked} onChange={onToggle}>
          <span className="track__no">{number}</span>
          <span className="track__title">{track.title}</span>
        </Checkbox>
        <span className="track__meta">
          {stage ? <span className={`stage stage--${stage}`}>{t(STAGE_KEY[stage])}</span>
            : track.downloaded ? <span className="muted">{t("track.onDisk")}</span>
            : track.also_in[0] ? <span className="muted" title={track.also_in.join(", ")}>{t("track.inAlbum", { album: track.also_in[0] })}</span>
            : null}
          <span className="muted num">{formatDuration(track.duration_ms)}</span>
        </span>
      </div>
      {progress?.detail && <p className={`track__detail ${stage === "done" ? "track__detail--warn" : ""}`}>{engine(progress.detail)}</p>}
      {needsHelp && !linkOpen && (
        <div className="track__fix">
          {stage !== "done" && <Button variant="ghost" onClick={onRetry}>{t("track.retry")}</Button>}
          <Button variant="ghost" onClick={() => setLinkOpen(true)}>{t("track.useLink")}</Button>
        </div>
      )}
      {linkOpen && (
        <form className="track__link" onSubmit={(e) => void submit(e)}>
          <TextField label={t("track.linkLabel", { title: track.title })} hideLabel placeholder="https://www.youtube.com/watch?v=…"
            value={link} onChange={(e) => { setLink(e.currentTarget.value); setLinkError(null); }} maxLength={300}
            aria-invalid={linkError ? true : undefined} aria-describedby={linkError ? errorId : undefined} autoFocus />
          <Button type="submit" variant="primary" disabled={!link.trim()}>{t("track.linkDownload")}</Button>
          <Button variant="ghost" onClick={() => { setLinkOpen(false); setLinkError(null); }}>{t("track.cancel")}</Button>
          {linkError && <p id={errorId} className="error track__link-error" role="alert">{linkError}</p>}
        </form>
      )}
    </li>
  );
}
