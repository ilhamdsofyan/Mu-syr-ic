import { useCallback, useEffect, useMemo, useState } from "react";
import { convertFileSrc } from "@tauri-apps/api/core";
import { revealItemInDir } from "@tauri-apps/plugin-opener";
import { Button } from "../../components/ui/Button";
import { Icon } from "../../components/ui/Icon";
import { IconButton } from "../../components/ui/IconButton";
import { TextField } from "../../components/ui/TextField";
import { useToast } from "../../components/ui/Toast";
import { useI18n } from "../../lib/i18n";
import { errorText, type Load } from "../../lib/load";
import { request } from "../../lib/sidecar";
import { isHistoryEntry, isLibraryTrack, listOf, type HistoryEntry, type LibraryTrack } from "../../lib/types";
import { usePlayer } from "../player/PlayerProvider";
import type { PlayItem } from "../player/queue";
import { useQueueActions } from "../player/useQueueActions";

let uidCounter = 0;
const toItems = (album: HistoryEntry, tracks: LibraryTrack[]): PlayItem[] =>
  tracks.map((t) => ({ ...t, uid: `${t.path}#${uidCounter++}`, album: album.album, artist: album.artist }));

/** Case- and accent-insensitive, so "beyonce" finds "Beyoncé". */
const fold = (s: string): string => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

function AlbumTracks({ album, refreshKey, onBack, onPlayed }: { album: HistoryEntry; refreshKey: number; onBack: () => void; onPlayed: () => void }) {
  const { t, engine } = useI18n();
  const player = usePlayer();
  const notify = useToast();
  const { addToQueue } = useQueueActions();
  const [tracks, setTracks] = useState<Load<LibraryTrack[]>>({ state: "loading" });
  const showFolder = (folder: string) =>
    void revealItemInDir(folder).catch(() => notify({ message: t("toast.folderFailed"), tone: "error", key: "folder" }));

  useEffect(() => {
    let cancelled = false;
    request("library_tracks", { collection_id: album.collection_id }, listOf(isLibraryTrack))
      .then((data) => !cancelled && setTracks({ state: "ok", data }))
      .catch((err: unknown) => !cancelled && setTracks({ state: "error", message: errorText(err) }));
    return () => { cancelled = true; };
  }, [album.collection_id, refreshKey]);

  const list = tracks.state === "ok" ? tracks.data : [];
  const cover = list.find((x) => x.cover)?.cover ?? null;
  const multiDisc = list.some((x) => x.disc > 1);
  const play = (start: number) => {
    player.playList(toItems(album, list), start);
    onPlayed();
  };

  return (
    <div className="lib-album">
      <div className="lib-album__bar">
        <Button variant="ghost" onClick={onBack}>← {t("lib.back")}</Button>
      </div>
      <div className="detail__head">
        {cover ? <img src={convertFileSrc(cover)} alt={t("search.coverAlt", { album: album.album })} width={120} height={120} />
          : <span className="cover-empty" aria-hidden="true"><Icon name="note" size={36} /></span>}
        <div>
          <p className="eyebrow">{t("lib.eyebrow", { n: list.length })}</p>
          <h2>{album.album}</h2>
          <p className="muted">{album.artist}{album.year ? ` · ${album.year}` : ""}</p>
          <div className="lib-album__actions">
            <Button variant="primary" disabled={list.length === 0} onClick={() => play(0)}>
              <Icon name="play" size={18} /> {t("lib.playAlbum")}
            </Button>
            <Button disabled={list.length === 0} onClick={() => addToQueue(toItems(album, list))}>
              <Icon name="plus" size={18} /> {t("lib.addQueue")}
            </Button>
            {album.folder_path && (
              <Button variant="ghost" onClick={() => album.folder_path && showFolder(album.folder_path)}>{t("lib.showFolder")}</Button>
            )}
          </div>
        </div>
      </div>
      {tracks.state === "loading" && <p className="muted pad">{t("lib.loadingSongs")}</p>}
      {tracks.state === "error" && <p className="error pad" role="alert">{engine(tracks.message)}</p>}
      {tracks.state === "ok" && list.length === 0 && <p className="muted pad">{t("lib.noFiles")}</p>}
      {list.length > 0 && (
        <ol className="lib-tracks">
          {list.map((x, i) => {
            const playingThis = player.current?.path === x.path;
            const number = multiDisc ? `${x.disc}-${String(x.track).padStart(2, "0")}` : String(x.track).padStart(2, "0");
            return (
              <li key={x.path} className="lib-track" data-playing={playingThis || undefined}>
                <Button variant="row" aria-current={playingThis || undefined} aria-label={t("lib.playTrack", { title: x.title })}
                  onClick={() => play(i)}>
                  <span className="track__no num">
                    {playingThis && player.playing
                      ? <span className="eq" role="img" aria-label={t("lib.playing")}><span /><span /><span /></span>
                      : number}
                  </span>
                  <span className="lib-track__title">{x.title}</span>
                  {x.has_lyrics && <span className="muted lib-track__tag">{t("lib.lyrics")}</span>}
                </Button>
                <IconButton icon="plus" label={t("lib.addTrack", { title: x.title })} onClick={() => addToQueue(toItems(album, [x]))} />
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

export function LibraryView({ refreshKey, onPlayed }: { refreshKey: number; onPlayed: () => void }) {
  const { t, engine } = useI18n();
  const [history, setHistory] = useState<Load<HistoryEntry[]>>({ state: "loading" });
  const [open, setOpen] = useState<HistoryEntry | null>(null);
  const [query, setQuery] = useState("");

  const load = useCallback(async () => {
    try {
      const data = await request("history", {}, listOf(isHistoryEntry));
      setHistory({ state: "ok", data });
      setOpen((prev) => (prev && data.some((h) => h.collection_id === prev.collection_id) ? prev : null));
    } catch (err) {
      setHistory({ state: "error", message: errorText(err) });
    }
  }, []);

  useEffect(() => { void load(); }, [load, refreshKey]);

  const all = history.state === "ok" ? history.data : [];
  const shown = useMemo(() => {
    const q = fold(query.trim());
    return q ? all.filter((h) => fold(`${h.album} ${h.artist}`).includes(q)) : all;
  }, [all, query]);

  if (open) {
    return <main className="library"><AlbumTracks album={open} refreshKey={refreshKey} onBack={() => setOpen(null)} onPlayed={onPlayed} /></main>;
  }

  return (
    <main className="library">
      <div className="lib-head">
        <h2>{t("lib.title")}</h2>
        {all.length > 0 && <span className="muted num">{t("lib.count", { n: all.length })}</span>}
      </div>
      {all.length > 0 && (
        <div className="lib-search" role="search">
          <TextField label={t("lib.searchLabel")} hideLabel type="search" placeholder={t("lib.searchPlaceholder")}
            value={query} onChange={(e) => setQuery(e.currentTarget.value)} maxLength={200} />
        </div>
      )}
      {history.state === "loading" && <p className="muted">{t("lib.loading")}</p>}
      {history.state === "error" && (
        <p className="error" role="alert">{engine(history.message)} <Button variant="ghost" onClick={() => void load()}>{t("lib.retry")}</Button></p>
      )}
      {history.state === "ok" && all.length === 0 && <p className="muted">{t("lib.empty")}</p>}
      {all.length > 0 && shown.length === 0 && (
        <p className="muted">{t("lib.noMatch", { q: query.trim() })} <Button variant="ghost" onClick={() => setQuery("")}>{t("lib.clear")}</Button></p>
      )}
      {shown.length > 0 && (
        <ul className="lib-list">
          {shown.map((h) => (
            <li key={h.collection_id}>
              <Button variant="row" onClick={() => setOpen(h)}>
                <span className="album-row__text">
                  <span className="album-row__title">{h.album}</span>
                  <span className="muted">{[h.artist, h.year].filter(Boolean).join(" · ")}</span>
                </span>
                <span className="badge badge--partial num">{h.downloaded_tracks}/{h.track_count ?? "?"}</span>
              </Button>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
