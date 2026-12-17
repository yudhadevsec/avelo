# Avelo 1.9.7 release notes

Performance upgrade with the safety checks kept.
Test suite: 374 passed, up from 358 in 1.9.6.

![Avelo v1.9.7 performance chart](assets/avelo-performance-v197.png)

## What changed

- Safe optimistic revalidation. Cached refs are never clicked
  without fresh fingerprint, bounds, window, and settle checks.
  The cache only chooses a cheaper targeted revalidation path.
- Targeted revalidation now runs on the same foreground UI
  Automation tree as the snapshot, with strict identity
  matching: runtime id first, then automation id, role, name,
  and exact bounds. A different window, different bounds, a
  Win32 source, or an ambiguous match is not clicked. It falls
  back to a full snapshot.
- Adaptive settle and parallel CDP plus UI tree detection.
  OCR stays a fallback for changed regions.
- UI tree cache invalidated by frame diff, refresh, and age.
- Async audit queue with flush on shutdown and emergency stop.
  A full queue waits for space, then falls back to a
  synchronous write. Entries are not dropped silently.
- `GET /metrics/latency` with avg, median, p50, p95, max,
  and last per stage, plus detection counters:
  targeted_revalidate_success, targeted_revalidate_failed,
  full_detect, cache_hit, cache_miss, ocr_timeout,
  ocr_completed. Doctor performance status included.
- Doctor grows from 14 to 15 checks.
- OCR fallback timeout `AVELO_OCR_TIMEOUT_MS`, default
  6000 ms, clamped 1000 to 30000, 0 disables. Slow
  machines can raise it. Explicit OCR endpoints are not
  capped.
- Flags: `AVELO_OPTIMISTIC`, `AVELO_ADAPTIVE_SETTLE`,
  `AVELO_PARALLEL_DETECT`, `AVELO_TREE_CACHE`,
  `AVELO_ASYNC_AUDIT`.

## Windows benchmark, honest numbers

Measured on a real Windows laptop, Windows laptop,
17 December 2026. Full record: `BENCHMARK-WINDOWS-1.9.7.md`.

Final targeted session:

- Click Calculator Seven by ref: 10/10 passed.
- Counter: targeted_revalidate_success 11 (10 clicks plus
  1 set_text), targeted_revalidate_failed 0, full_detect 0.
- Median server act time 1,820 ms, p95 2,125 ms,
  range 1,468 to 2,219 ms.
- set_text Notepad passed with exact readback.

That median is not 150 ms. At 1,820 ms median and
2,125 ms p95, act time is well above a 150 ms target.
The server total includes fresh UI Automation revalidation
and synchronous settle checks before the click. Targeted
revalidation works, but the result is not instant.

Early failure, recorded as it happened: the first Windows
builds never succeeded at targeted revalidation. The success
counter stayed at 0. Clicks first failed 10 of 10 with
409 stale_ref and zero clicks. After a fallback fix, clicks
passed 10 of 10 through full-snapshot fallback instead, at
median client act 3,884 ms including proxy overhead. The
cause was the targeted query searching a window-title tree
that fell back to Win32 and could not see XAML elements.
The 3,884 ms client number and the 1,820 ms server number
were measured differently, so they are not a pure speedup
ratio.

Against 1.9.6:

- Delta read: 722 B in 1.9.6, 711 to 752 B across 1.9.7
  sessions. Essentially unchanged, no size claim.
- Doctor: 14 checks in 1.9.6, 15 checks in 1.9.7.
  Doctor 15/15, stale_ref with zero clicks, and a clean
  audit were proven earlier on 17 December on the build
  before the targeted fix. They were not repeated in the
  final targeted session.
- Test suite: 358 passed in 1.9.6, 374 passed in 1.9.7.
