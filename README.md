# ComfyUI-H3-LatentContinuation

**by Raspberry Productions**

Seamless sequential MiniMax H3 clips for ComfyUI: chain video segments with
an invisible join by pining the previous clip's **ending latent** at the
next clip's head - no last-frame-as-reference drift.

## Changelog

**1.4.1** — Pin-provenance fix for `use_tail`-off runs. A chain-mode Load
always re-executes and writes a pin record naming the checkpoint it read,
but a render with `use_tail` off pins nothing — the checkpoint Save consumed
that record anyway and journaled a false "(pinned from NNN)" for what was
actually a fresh render. `H3ContinueFromLatent` now voids the pin record
whenever it runs with `use_tail` off (and says so in its `info` string), so
the journal and lineage report the truth: "(fresh run)", `pinned_from = 0`.
Typical case: an experiment or plate-test render through a chain-enabled
graph. If a past journal line claimed a pin you did not make, the render was
still correct — only the provenance note was wrong. 150 unit checks.

**1.4.0** — New node: **H3ChainStatus**. The journal, head pointer and
lineage live on disk next to the tails (`output/H3_LATENTS/`) — invisible
unless you know to go looking there. H3ChainStatus surfaces them inside the
workflow itself: wire `H3SaveEndingLatent`'s `file` output into its
`saved_file` input and it executes right after every save, printing the
chain state — head pointer, checkpoint count, the current lineage branch
with per-clip pin provenance (your rerun map), and the journal tail — as
text on the node itself and as a STRING for any text display node
(e.g. PreviewAny). Re-executes unconditionally every run, like the
chain-mode Load, so the report is always fresh. 143 unit checks.

**1.3.0** — Validation-defer fix (wired-input blindness). ComfyUI does not pass
link-converted inputs to `VALIDATE_INPUTS`: when the Load node's widgets are
wired from another node (e.g. a controls fan), validation receives only
defaults and cannot see `allow_missing`/`chain_name`. The missing-file and
missing-head checks therefore hard-failed **first-run queues** of wired graphs
with a false "Unknown latent file" 400 — even with `allow_missing` correctly
on. Validation is now advisory: every existence check defers to execution
time, where wired values resolve and the loader raises the precise error (or
fresh-runs cleanly with `allow_missing` on). Explicit `start_at` /
`start_after_clip` pins still validate at queue time when typed literally.
(Also fixes the repo test suite's stale pre-rename module path.)

**1.2.0** — Cache-race fix. ComfyUI fingerprints a node's inputs at QUEUE time,
but a checkpoint chain's head pointer rolls at EXECUTION time (when the previous
clip's Save runs). Queueing clip N+1 while clip N is still rendering therefore
fingerprinted the pre-roll head, matched the previous run's cache entry, and served
a STALE continuation tail - the queued beat silently chained from an old
checkpoint, with no error and no journal LOAD line. The Load node now busts the
output cache unconditionally in chain mode, so every beat resolves the head at
execution time and always journals its LOAD line.

**1.1.0** - Per-chain `.lineage` file, rerun by clip number (`start_after_clip`),
cache-proof pin provenance (Load->Save pin handshake), rerun tripwires.

## The problem

The common way to chain H3 clips - decode the last clip's final frame and
feed it back as a reference image - does not actually pin anything. In the
H3 reference-to-video path the image is *reference conditioning*: the model
**reconstructs** it every step, so composition, pose and camera drift
across the join and the seam jumps.

This pack keeps the **native ending latent** (video + audio) straight off
the sampler, before any VAE decode, and pins it into the next clip's
latent with a zero noise mask. The stock sampler's per-step mask merge
keeps those tokens at their exact values through every denoise step, so
the continuation clip opens on the *literal* latent the previous clip
ended on, and the model renders forward from that context.

## Nodes

| Node | What it does |
|---|---|
| **H3ExtractEndingLatent** | Slices the last N video tokens (plus the matching audio tail) off the sampler's LATENT output - raw, with source-aligned frame-grid metadata. |
| **H3SaveEndingLatent** | Persists the tail to `output/H3_LATENTS/` as safetensors (raw tensors + grid metadata). Modes: checkpoint chain (archive every tail as `name_001, name_002, ...` + head pointer + journal), fixed name (overwrite, previous kept as `.bak`), or archive-only auto-increment. |
| **H3LoadEndingLatent** | Loads a tail back. Fixed-file mode, or **chain mode**: `chain_name` follows the `name.head` pointer; `start_at = N` pins a rerun to checkpoint N; `allow_missing` renders clip 1 fresh when no checkpoint exists yet. |
| **H3ContinueFromLatent** | Pins the tail at the head of the fresh clip's latent and outputs the zero noise mask that protects it every sampler step. `pin_audio` carries voice / room tone too. `use_tail` is the continue / render-fresh switch. |
| **H3TrimClipHead** | Drops the replayed overlap frames (and matching audio samples) from the decoded output, so the saved clip starts where the previous one ended with no duplicate frames. Trim count comes straight from the tail's grid metadata. |
| **H3ChainControls** | One panel for every chain knob (chain name, start_at, use_tail, pin_audio, allow_missing, slices, save mode). Outputs wire into the matching widget inputs on the other nodes. Disconnect any wire and that node's own control takes over again - nothing is forced through the panel. |
| **H3ChainStatus** | Live chain state as text, refreshed at the end of every run: head pointer, checkpoint count, the current lineage branch (which clip continued from which checkpoint — your rerun map), and the journal tail. Wire the Save node's `file` output into `saved_file` and it runs right after each save and names the chain automatically; its STRING output feeds any text display node (e.g. PreviewAny). |

## Wiring

```
                    +--> H3ExtractEndingLatent(slices=3) --> H3SaveEndingLatent
                    |         (tail latents, output/H3_LATENTS/)
conditioning --> H3LoadEndingLatent --> H3ContinueFromLatent --> sampler
(video+audio)                          |        ^
                                       |        +-- trim_frames
                                       v
                                   H3TrimClipHead <-- VAEDecode / VAEDecodeAudio
                                       |
                                  CreateVideo --> SaveVideo
```

Optional but recommended: also wire `H3SaveEndingLatent`'s `file` output →
**H3ChainStatus**.saved_file → any text display node. After every run the
canvas then shows the chain's head pointer, checkpoint count, lineage branch
and journal tail — no file diving, no guessing which checkpoint to rerun
from.

Ready-to-run examples (no external images, text-to-video conditioning):

- [`workflows/basic_continuation.json`](workflows/basic_continuation.json) -
  the self-chaining one-branch graph. **Queue it once per clip**: the
  first queue renders fresh and stores the ending as checkpoint 1; every
  later queue continues from the previous ending and stores its own.
- [`workflows/checkpoint_branching.json`](workflows/checkpoint_branching.json) -
  same graph with the checkpoint-chain controls and a run-info preview,
  plus a walkthrough note for the partial-rerun flow (fix a bad clip,
  rerun from the checkpoint it started at, keep everything else).

## Checkpoints

A **checkpoint is the sampler's ending latent**, not the exported media.
It is written the moment the render finishes, so a failed video export
never costs the render: the tail is on disk, re-run the export or the
next clip from it. Files live under `output/H3_LATENTS/`:

```
mychain_001.safetensors   mychain_002.safetensors   ...
mychain.head              -> mychain_002.safetensors
mychain.journal           append-only: LOAD/SAVE lines with timestamps
mychain.lineage           clip ordinal -> checkpoint map (v1.1)
```

**Partial rerun**: if clip 5 of a chain looks wrong, fix its prompt, set
`start_at` to the checkpoint it *started from* (clip 5 loaded
checkpoint 4 -> `start_at = 4`), queue it - it re-renders from checkpoint
4 and saves a new checkpoint; then set `start_at` back to 0 and queue the
rest. Original checkpoints are never overwritten. A missing explicit
checkpoint fails loudly; a missing head on a fresh chain follows the
`allow_missing` first-run rule.

**Rerun by clip number (v1.1)**: `start_after_clip = N` on the panel
continues from the ending of clip N - no checkpoint-id bookkeeping. It
resolves through the chain's `.lineage` file (clips created before v1.1
bootstrap theirs from the journal automatically) and takes precedence
over `start_at`. Provenance is cache-proof: the Load node records what
each run pinned, and the checkpoint Save journals it
(`SAVE checkpoint 006 -> ... (pinned from 004)`), even when ComfyUI
cached the Load node. Pinning behind the head is announced as
`RERUN: pinning ...` in the node info and the journal.

**Non-obvious rerun cases**:

- **Checkpoint ids are not clip numbers.** After the first rerun, redoing
  clip 2 saves a *new* checkpoint id while the clip number stays 2. Use
  `start_after_clip` (id resolution is automatic); keep raw `start_at`
  for pinning a specific checkpoint id on pre-v1.1 chains.
- **Redoing clip 1 / a fresh take has no pin.** There is no "clip 0" to
  start after: use a **new `chain_name`** and render fresh
  (`start_at = 0`, `allow_missing` on, `use_tail` off). Re-queueing the
  same chain name with `start_at = 0` **follows the head and pins the
  broken take's ending** - that renders a *continuation* of the bad clip,
  not a redo. The abandoned chain stays archived on disk.
- **After any rerun, reset the knobs.** Set `start_at` and
  `start_after_clip` back to 0 before queueing new clips - a stale pin
  continues the chain from the wrong checkpoint. The Load node detects
  this and warns `RERUN: pinning 001 while the head is at 005`.
- **The lineage file is the current branch**, not the full history:
  rerun rows truncate it. Pre-v1.1 chains bootstrap it from the journal
  on first touch; delete the `.lineage` file to rebuild it.

**Series without continuation** (independent fresh clips - no chaining):

- **Option A - throwaway series, zero bookkeeping**: `use_tail` off +
  **mute the Save node** + queue everything. Every render is fresh and
  independent. Keep the Load node *un-muted* - muting Load starves the
  sampler's latent input. The console prints
  `WARNING: use_tail is OFF but a real tail is wired` on each run: that
  is the fresh-mode confirmation, not an error. Point `chain_name` at a
  scratch name (`series_scratch_`) so Load's journal lines stay out of
  your real chains.
- **Option B - series with archived endings (cherry-pickable later)**:
  `save_mode` = `archive only` + `use_tail` off. No head pointer is
  written, so every clip renders fresh, but each ending latent is kept as
  `name_001`, `_002`, ... To continue from *one* of them later: switch
  `save_mode` back to `checkpoint chain` and set `start_at = NNN` (raw
  checkpoint id - archive files have no lineage ordinals); the chain
  grows from exactly that take.

Single-writer operation: one ComfyUI queue runs one prompt at a time, and
the chain assumes that. Do not point two simultaneous ComfyUI instances
at the same chain name.

## Recommended settings

- **slices = 3** (9 pinned frames at 24 fps) - production setting; the
  measured seam was indistinguishable from ordinary frame-to-frame motion.
  **slices = 1** (4 frames) produces a visible jump - do not use.
- Clips must share the same canvas (width/height) - continuation pins
  latents, it cannot re-project them. The node errors loudly on mismatch.
- Clip durations may differ; both must be on the H3 frame grid
  (`5 + 17k` frames - the stock conditioning nodes align to it).

## Models (not bundled)

Requires the ComfyUI core MiniMax H3 implementation
(`comfy_extras/nodes_minimax_h3.py`, present in ComfyUI 0.44+) and the
MiniMax H3 model set, e.g. from the
[Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3)
Hugging Face repository: the H3 diffusion model (an int8 pruned build such
as `minimax_h3_fl2va_pruned_int8_convrot.safetensors`), the Qwen3-VL text
encoder (`qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`), the video VAE
(`minimax_h3_video_vae_fp16.safetensors`) and the audio VAE
(`minimax_h3_audio_vae_fp32.safetensors`). No weights are redistributed
by this pack.

## Install

**ComfyUI Manager**: search "H3 Latent Continuation" (or the package id)
in the node browser, install, restart ComfyUI.

**Manual**: clone into `custom_nodes/` and restart ComfyUI (custom nodes
load only at boot):

```bash
cd /path/to/ComfyUI/custom_nodes
git clone https://github.com/bneyjr/ComfyUI-H3-LatentContinuation.git
```

No dependencies beyond ComfyUI itself (torch + safetensors ship with it).

## Troubleshooting

- **Nodes missing after install** - custom nodes load at boot; fully
  restart ComfyUI, not just refresh the browser.
- **The Load dropdown doesn't show a file that exists** - the combo is
  read when the page loaded. F5 and reopen the node, or use chain mode
  (chain_name + head pointer), which reads the directory at run time.
- **"canvas mismatch"** - the continuation clip's width/height differ
  from the saved tail's. Set both clips to the same canvas.
- **Trim count looks off after hand-editing a tail file** - a tail saved
  without extractor metadata loses the source grid alignment; always
  extract via H3ExtractEndingLatent.
- **First clip of a chain renders fresh** - that is `allow_missing`
  first-run mode, not a bug; the clip seeds its own checkpoint for the
  next queue.

## Tested

- Unit suite: 150 checks (frame-grid math incl. source alignment,
  save/load roundtrip bit-exactness, mask enforcement, checkpoint chain,
  branch lineage, controls passthrough) - `python tests/test_h3_latent_continue.py`
- Executor E2E on ComfyUI 0.47.1 (CPU) and live production use on
  ComfyUI 0.48.2 (RTX 4070, 12 GB): two ~11-12 s H3 dialogue clips joined
  with the 9-frame overlap; the seam measured indistinguishable from
  normal motion and passed a blind NLE splice review. Longer chains and
  the checkpoint journal are unit-tested; 4+ segment production chains
  have not been separately validated - no compatibility beyond the above
  is claimed.

## License

GPL-3.0 - see [LICENSE.txt](LICENSE.txt).
© 2026 Raspberry Productions.
