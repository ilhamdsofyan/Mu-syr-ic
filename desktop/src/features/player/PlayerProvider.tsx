import { createContext, useContext, useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import { convertFileSrc } from "@tauri-apps/api/core";
import { currentItem, hasNext, hasPrevious, initialQueue, queueReducer, type PlayItem, type QueueState } from "./queue";

type PlayerApi = {
  state: QueueState;
  current: PlayItem | null;
  playing: boolean;
  canNext: boolean;
  canPrevious: boolean;
  volume: number;
  muted: boolean;
  /** The current song failed to load (moved, renamed or deleted). */
  error: boolean;
  /** Exact playback position, for animations that need more than the ~4 Hz time updates. */
  getTime: () => number;
  playList: (items: PlayItem[], start: number, shuffle?: boolean) => void;
  enqueue: (items: PlayItem[]) => void;
  playAt: (index: number) => void;
  toggle: () => void;
  stop: () => void;
  next: () => void;
  previous: () => void;
  seek: (seconds: number) => void;
  setVolume: (value: number) => void;
  toggleMute: () => void;
  toggleShuffle: () => void;
  cycleLoop: () => void;
  remove: (index: number) => void;
  insertUpcoming: (items: PlayItem[], at: number) => void;
  clearUpcoming: () => void;
  clear: () => void;
};

type PlayerTime = { time: number; duration: number };

const PlayerContext = createContext<PlayerApi | null>(null);
const TimeContext = createContext<PlayerTime>({ time: 0, duration: 0 });

const RESTART_THRESHOLD_S = 3;

export function PlayerProvider({ children }: { children: ReactNode }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  if (audioRef.current === null) {
    audioRef.current = new Audio();
    audioRef.current.preload = "metadata";
  }
  const audio = audioRef.current;

  const [state, dispatch] = useReducer(queueReducer, initialQueue);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState<PlayerTime>({ time: 0, duration: 0 });
  const [volume, setVolumeState] = useState(0.9);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState(false);
  const current = currentItem(state);

  // Audio element -> React state.
  useEffect(() => {
    const onTime = () => setTime({ time: audio.currentTime, duration: Number.isFinite(audio.duration) ? audio.duration : 0 });
    const onPlay = () => setPlaying(true);
    const onPause = () => setPlaying(false);
    const onEnded = () => dispatch({ type: "ended" });
    const onError = () => {
      if (!audio.getAttribute("src")) return;
      setPlaying(false);
      setError(true);
      dispatch({ type: "pause" });
    };
    audio.addEventListener("timeupdate", onTime);
    audio.addEventListener("durationchange", onTime);
    audio.addEventListener("play", onPlay);
    audio.addEventListener("pause", onPause);
    audio.addEventListener("ended", onEnded);
    audio.addEventListener("error", onError);
    return () => {
      audio.removeEventListener("timeupdate", onTime);
      audio.removeEventListener("durationchange", onTime);
      audio.removeEventListener("play", onPlay);
      audio.removeEventListener("pause", onPause);
      audio.removeEventListener("ended", onEnded);
      audio.removeEventListener("error", onError);
      audio.pause();
    };
  }, [audio]);

  // Load the current song whenever the queue asks for a (re)load.
  useEffect(() => {
    setError(false);
    if (!current) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      setTime({ time: 0, duration: 0 });
      return;
    }
    audio.src = convertFileSrc(current.path);
    audio.currentTime = 0;
    setTime({ time: 0, duration: 0 });
    if (state.wantPlay) {
      audio.play().catch(() => setPlaying(false));
    }
    // Only a new load token means "load now" (the same song can be reloaded, e.g. "repeat one");
    // play/pause changes without a reload are handled by the next effect.
  }, [state.loadToken]);

  useEffect(() => {
    if (!current || !audio.getAttribute("src")) return;
    if (state.wantPlay && audio.paused) audio.play().catch(() => setPlaying(false));
    if (!state.wantPlay && !audio.paused) audio.pause();
  }, [state.wantPlay, current, audio]);

  useEffect(() => {
    audio.volume = volume;
    audio.muted = muted;
  }, [audio, volume, muted]);

  const api = useMemo<PlayerApi>(() => {
    const resumeOrPlay = () => {
      dispatch({ type: "play" });
      if (current && audio.getAttribute("src") && audio.paused) {
        audio.play().catch(() => setPlaying(false));
      }
    };
    const previous = () => {
      if (audio.currentTime > RESTART_THRESHOLD_S || !hasPrevious(state)) {
        audio.currentTime = 0;
        return;
      }
      dispatch({ type: "previous" });
    };
    return {
      state, current, playing, volume, muted, error,
      getTime: () => audio.currentTime,
      canNext: hasNext(state),
      canPrevious: current !== null,
      playList: (items, start, shuffle) => dispatch({ type: "playList", items, start, shuffle }),
      enqueue: (items) => dispatch({ type: "enqueue", items }),
      playAt: (index) => dispatch({ type: "playAt", index }),
      toggle: () => (playing ? dispatch({ type: "pause" }) : resumeOrPlay()),
      stop: () => {
        dispatch({ type: "pause" });
        audio.pause();
        audio.currentTime = 0;
      },
      next: () => dispatch({ type: "next" }),
      previous,
      seek: (seconds) => {
        if (Number.isFinite(seconds)) audio.currentTime = seconds;
      },
      setVolume: (value) => {
        setVolumeState(Math.min(Math.max(value, 0), 1));
        setMuted(false);
      },
      toggleMute: () => setMuted((m) => !m),
      toggleShuffle: () => dispatch({ type: "toggleShuffle" }),
      cycleLoop: () => dispatch({ type: "cycleLoop" }),
      remove: (index) => dispatch({ type: "remove", index }),
      insertUpcoming: (items, at) => dispatch({ type: "insertUpcoming", items, at }),
      clearUpcoming: () => dispatch({ type: "clearUpcoming" }),
      clear: () => dispatch({ type: "clear" }),
    };
  }, [state, current, playing, volume, muted, error, audio]);

  // Windows media keys and the system media overlay.
  useEffect(() => {
    if (!("mediaSession" in navigator)) return;
    const session = navigator.mediaSession;
    session.metadata = current
      ? new MediaMetadata({
        title: current.title, artist: current.artist, album: current.album,
        artwork: current.cover ? [{ src: convertFileSrc(current.cover), sizes: "600x600", type: "image/jpeg" }] : [],
      })
      : null;
    session.playbackState = current ? (playing ? "playing" : "paused") : "none";
    const handlers: [MediaSessionAction, MediaSessionActionHandler][] = [
      ["play", () => {
        dispatch({ type: "play" });
        if (current && audio.getAttribute("src") && audio.paused) {
          audio.play().catch(() => setPlaying(false));
        }
      }],
      ["pause", () => dispatch({ type: "pause" })],
      ["stop", api.stop],
      ["nexttrack", api.next],
      ["previoustrack", api.previous],
    ];
    for (const [action, handler] of handlers) session.setActionHandler(action, handler);
    return () => {
      for (const [action] of handlers) session.setActionHandler(action, null);
    };
  }, [current, playing, api]);

  return (
    <PlayerContext.Provider value={api}>
      <TimeContext.Provider value={time}>{children}</TimeContext.Provider>
    </PlayerContext.Provider>
  );
}

export function usePlayer(): PlayerApi {
  const api = useContext(PlayerContext);
  if (!api) throw new Error("usePlayer must be used inside <PlayerProvider>");
  return api;
}

/** Playback position; only components that show time should read it (it changes ~4 times a second). */
export const usePlayerTime = (): PlayerTime => useContext(TimeContext);
