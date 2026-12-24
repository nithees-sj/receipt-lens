import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { Button } from './Button';
import styles from './PhotoViewer.module.css';

const ZOOMS = [1, 1.5, 2, 3] as const;
const HIDDEN: CSSProperties = { visibility: 'hidden' };

interface PhotoViewerProps {
  src: string | null;
  alt: string;
  /** Signed photo links expire after five minutes; ask for a fresh one when loading fails. */
  onExpired?: () => void;
}

interface Size {
  width: number;
  height: number;
}

/**
 * Work out the box the turned photo needs, so the frame scrolls correctly when
 * zoomed in. CSS transforms do not change layout, so the sizes are set directly.
 */
function geometry(natural: Size, frame: Size, quarterTurns: number, zoom: number) {
  const sideways = quarterTurns % 2 === 1;
  const seenWidth = sideways ? natural.height : natural.width;
  const seenHeight = sideways ? natural.width : natural.height;
  const scale = Math.min(frame.width / seenWidth, frame.height / seenHeight) * zoom;
  const box = { width: seenWidth * scale, height: seenHeight * scale };
  const image = { width: natural.width * scale, height: natural.height * scale };
  return {
    box: { width: `${String(box.width)}px`, height: `${String(box.height)}px` } as CSSProperties,
    image: {
      width: `${String(image.width)}px`,
      height: `${String(image.height)}px`,
      left: `${String((box.width - image.width) / 2)}px`,
      top: `${String((box.height - image.height) / 2)}px`,
      transform: `rotate(${String(quarterTurns * 90)}deg)`,
    } as CSSProperties,
  };
}

export function PhotoViewer({ src, alt, onExpired }: PhotoViewerProps) {
  const frameRef = useRef<HTMLDivElement>(null);
  const [frame, setFrame] = useState<Size | null>(null);
  const [natural, setNatural] = useState<Size | null>(null);
  const [zoomIndex, setZoomIndex] = useState(0);
  const [turns, setTurns] = useState(0);

  useEffect(() => {
    const element = frameRef.current;
    if (!element) return undefined;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setFrame({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);

  const zoom = ZOOMS[zoomIndex] ?? 1;
  const layout = natural && frame ? geometry(natural, frame, turns, zoom) : null;
  // The frame takes the photo's own shape (turned, if rotated), so there are no empty bands.
  const sideways = turns % 2 === 1;
  const shape: CSSProperties = {
    aspectRatio: !src
      ? '16 / 9'
      : natural
        ? `${String(sideways ? natural.height : natural.width)} / ${String(sideways ? natural.width : natural.height)}`
        : '3 / 4',
  };

  return (
    <figure className={styles.viewer} aria-label="Photo of the bill">
      <div className={styles.tools} role="toolbar" aria-label="Photo controls">
        <Button
          variant="quiet"
          icon="zoomOut"
          iconLabel="Zoom out"
          isDisabled={!src || zoomIndex === 0}
          onPress={() => {
            setZoomIndex((index) => Math.max(0, index - 1));
          }}
        />
        <span className={styles.zoom} aria-live="polite">
          {Math.round(zoom * 100)}%
        </span>
        <Button
          variant="quiet"
          icon="zoomIn"
          iconLabel="Zoom in"
          isDisabled={!src || zoomIndex === ZOOMS.length - 1}
          onPress={() => {
            setZoomIndex((index) => Math.min(ZOOMS.length - 1, index + 1));
          }}
        />
        <Button
          variant="quiet"
          icon="rotate"
          iconLabel="Rotate a quarter turn"
          isDisabled={!src}
          onPress={() => {
            setTurns((count) => (count + 1) % 4);
          }}
        />
        <Button
          variant="quiet"
          icon="fit"
          iconLabel="Fit the photo"
          isDisabled={!src || (zoomIndex === 0 && turns === 0)}
          onPress={() => {
            setZoomIndex(0);
            setTurns(0);
          }}
        />
      </div>
      {/* The frame scrolls when zoomed, so it must be reachable by keyboard. */}
      <div ref={frameRef} className={styles.frame} style={shape} tabIndex={zoomIndex > 0 ? 0 : -1}>
        {src ? (
          <div className={styles.canvas} style={layout?.box}>
            <img
              src={src}
              alt={alt}
              style={layout?.image ?? HIDDEN}
              onLoad={(event) => {
                const image = event.currentTarget;
                setNatural({ width: image.naturalWidth, height: image.naturalHeight });
              }}
              onError={onExpired}
            />
          </div>
        ) : (
          <p className={styles.placeholder}>The photo is not available.</p>
        )}
      </div>
    </figure>
  );
}
