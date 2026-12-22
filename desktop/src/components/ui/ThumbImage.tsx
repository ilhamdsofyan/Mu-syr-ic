import { useEffect, useRef, useState } from "react";

const MAX_CACHE_ENTRIES = 100;
const THUMB_PX = 96;
const MAX_CONCURRENT = 2;

const thumbCache = new Map<string, string>();
let activeDecodes = 0;
let sharedCanvas: HTMLCanvasElement | null = null;
const pendingQueue: Array<() => void> = [];

function getCache(src: string): string | undefined {
  const hit = thumbCache.get(src);
  if (hit !== undefined) {
    // Refresh LRU order.
    thumbCache.delete(src);
    thumbCache.set(src, hit);
  }
  return hit;
}

function putCache(src: string, dataUrl: string): void {
  if (thumbCache.has(src)) thumbCache.delete(src);
  thumbCache.set(src, dataUrl);
  while (thumbCache.size > MAX_CACHE_ENTRIES) {
    const oldest = thumbCache.keys().next().value;
    if (oldest === undefined) break;
    thumbCache.delete(oldest);
  }
}

function getCanvas(): HTMLCanvasElement | null {
  if (typeof document === "undefined") return null;
  if (!sharedCanvas) {
    sharedCanvas = document.createElement("canvas");
    sharedCanvas.width = THUMB_PX;
    sharedCanvas.height = THUMB_PX;
  }
  return sharedCanvas;
}

function pumpQueue(): void {
  while (activeDecodes < MAX_CONCURRENT && pendingQueue.length > 0) {
    const job = pendingQueue.shift();
    if (!job) break;
    activeDecodes += 1;
    job();
  }
}

function decodeToThumb(src: string): Promise<string> {
  const cached = getCache(src);
  if (cached !== undefined) return Promise.resolve(cached);

  return new Promise((resolve) => {
    pendingQueue.push(() => {
      const hit = getCache(src);
      if (hit !== undefined) {
        activeDecodes -= 1;
        pumpQueue();
        resolve(hit);
        return;
      }

      const img = new Image();
      img.crossOrigin = "anonymous";
      img.decoding = "async";

      const finish = (result: string) => {
        img.onload = null;
        img.onerror = null;
        img.src = "";
        activeDecodes -= 1;
        pumpQueue();
        resolve(result);
      };

      img.onload = () => {
        try {
          const canvas = getCanvas();
          const ctx = canvas?.getContext("2d");
          if (!canvas || !ctx || img.naturalWidth <= 0 || img.naturalHeight <= 0) {
            finish(src);
            return;
          }
          const side = Math.min(img.naturalWidth, img.naturalHeight);
          const sx = (img.naturalWidth - side) / 2;
          const sy = (img.naturalHeight - side) / 2;
          ctx.clearRect(0, 0, THUMB_PX, THUMB_PX);
          ctx.drawImage(img, sx, sy, side, side, 0, 0, THUMB_PX, THUMB_PX);
          const dataUrl = canvas.toDataURL("image/jpeg", 0.82);
          ctx.clearRect(0, 0, THUMB_PX, THUMB_PX);
          putCache(src, dataUrl);
          finish(dataUrl);
        } catch {
          finish(src);
        }
      };

      img.onerror = () => finish(src);
      img.src = src;
    });
    pumpQueue();
  });
}

type Props = {
  src: string;
  className?: string;
  alt?: string;
  width: number;
  height: number;
};

/**
 * Downscales high-res local cover artwork (typically 600×600 RGBA = ~1.4 MB) into a tiny
 * cached 96×96 JPEG thumbnail only when scrolled near the viewport.
 */
export function ThumbImage({ src, className, alt = "", width, height }: Props) {
  const [resolved, setResolved] = useState<string | null>(() => getCache(src) ?? null);
  const [inView, setInView] = useState<boolean>(() => getCache(src) !== undefined);
  const holderRef = useRef<HTMLSpanElement | null>(null);

  useEffect(() => {
    const cached = getCache(src);
    if (cached !== undefined) {
      setResolved(cached);
      setInView(true);
      return;
    }
    setResolved(null);
    const el = holderRef.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    setInView(false);
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setInView(true);
          io.disconnect();
        }
      },
      { rootMargin: "200px 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [src]);

  useEffect(() => {
    if (!inView || !src || resolved !== null) return;
    let cancelled = false;
    void decodeToThumb(src).then((url) => {
      if (!cancelled) setResolved(url);
    });
    return () => {
      cancelled = true;
    };
  }, [inView, src, resolved]);

  if (resolved) {
    return (
      <img
        className={className}
        src={resolved}
        alt={alt}
        width={width}
        height={height}
        decoding="async"
        draggable={false}
      />
    );
  }

  return (
    <span
      ref={holderRef}
      className={className ? `${className} lib-thumb-placeholder` : "lib-thumb-placeholder"}
      aria-hidden="true"
    />
  );
}
