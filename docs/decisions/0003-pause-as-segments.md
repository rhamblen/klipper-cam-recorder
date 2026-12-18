# 0003 — A pause ends a segment; segments are joined when the print ends

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

Prints pause for runouts and manual pauses, sometimes for a long time. Recording through a
pause gives minutes of a still, parked nozzle. A pause can also end in a cancel, a restart
of the printer, or the server losing the stream.

## Decision

- Each continuous run of printing is a **segment**: one ffmpeg process writing MKV.
  `paused` stops ffmpeg cleanly; resuming starts a new segment.
- MKV is used while writing because it's playable even if ffmpeg is killed mid-file.
- When the print ends, the segments are joined with ffmpeg's concat demuxer and `-c copy`
  (no re-encode) into one MP4 with `+faststart`, so it plays in a browser while loading.
- Every segment uses identical encoder settings, which is what makes the lossless join work.
- If the stream drops mid-print, the current segment ends and a new one starts when the
  stream returns, so a camera crash costs only the gap.

## Consequences

- One file per print, with paused time removed.
- Joining is fast (seconds) and lossless.
- The paused moment itself isn't shown. If that turns out to matter, a few seconds before a
  pause can be kept, since that's the end of the previous segment anyway.
