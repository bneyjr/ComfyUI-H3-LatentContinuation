"""Build the two public sample workflows for the standalone release pack.

Fetches exact node schemas (widget names/order) from the live rig
(ComfyUI 0.48.2, authoritative), then emits clean UI-format workflow JSON:

  workflows/basic_continuation.json    - self-chaining two-queue demo
  workflows/checkpoint_branching.json  - checkpoint chain + partial rerun

No private assets: text-to-video conditioning (no LoadImage), public
Comfy-Org/MiniMax-H3 model filenames, placeholder prompts.
© 2026 Raspberry Productions.
"""
import json
import os
import sys
import urllib.request

# Schema source: any running ComfyUI with the MiniMax H3 nodes installed.
# Default is a local server; point it elsewhere via the first CLI arg or
# COMFY_URL (e.g. http://localhost:8188). Never bake private hostnames in.
RIG = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
    "COMFY_URL", "http://localhost:8188")).rstrip("/")
OUT = os.path.dirname(os.path.abspath(__file__))
W, H, FRAMES = 864, 480, 90

PROMPT = (
    "[VISUAL] A woman in a long grey coat and a red scarf walks slowly "
    "through a snowy city street at dusk. Snow falls steadily, streetlights "
    "glow warm orange. The camera tracks alongside her in a steady medium "
    "shot.\n"
    "She speaks in a calm, even voice: \"EDIT THIS LINE PER CLIP.\"\n"
    "[SOUNDS] Her voice, calm and close: \"EDIT THIS LINE PER CLIP.\" Soft "
    "footsteps crunching in the snow, a gentle wind. No music. No other "
    "dialogue."
)

NOTE_RUN = (
    "## H3 Latent Continuation - basic chain\n\n"
    "**One branch, queue it once per clip.** Each queue run continues from "
    "the previous clip's ending latent and stores its own ending as the "
    "next checkpoint.\n\n"
    "1. Queue once -> first clip renders fresh (no checkpoint yet), its "
    "ending latent is saved as `H3_LATENTS/<chain>_001` and becomes the "
    "chain head.\n"
    "2. Queue again -> the clip CONTINUES from that ending: identical "
    "position, pose, lighting and audio across the join; the replayed "
    "overlap frames are trimmed from the saved video automatically.\n"
    "3. Edit the prompt line between queues; repeat for every clip.\n\n"
    "The H3ChainControls panel wires every chain knob (chain name, "
    "overlap depth, audio pinning, run mode). Disconnect any wire to "
    "control that node locally again.\n\n"
    "Requires the MiniMax H3 model set (see README). 864x480 @ 90 frames "
    "is the light demo budget."
)

NOTE_BRANCH = (
    "## H3 Latent Continuation - checkpoint chain / partial rerun\n\n"
    "Same graph as the basic chain, save mode `checkpoint chain`: every "
    "clip's ending is archived (`chain_001`, `chain_002`, ...), a "
    "`chain.head` pointer tracks the newest, and `chain.journal` logs "
    "every load/save. **Nothing is ever overwritten.**\n\n"
    "**Partial rerun** - clip 5 of a 10-clip chain looks wrong:\n\n"
    "1. Fix clip 5's prompt.\n"
    "2. On H3ChainControls set `start_at` to the checkpoint clip 5 "
    "STARTED from (clip 5 loaded checkpoint 4 -> `start_at = 4`).\n"
    "3. Queue the fixed clip: it re-renders from checkpoint 4 and saves "
    "a new checkpoint 11; the head pointer rolls forward.\n"
    "4. Set `start_at` back to 0, queue clips 6-10: they continue from "
    "the new chain of checkpoints. Original checkpoints stay on disk.\n\n"
    "`start_at = 0` follows the head pointer (normal chaining). The "
    "PreviewAny node shows which checkpoint each run loaded/saved - "
    "cross-check `output/H3_LATENTS/<chain>.journal`."
)


def oi(node_type):
    with urllib.request.urlopen(RIG + "/object_info/" + node_type, timeout=20) as r:
        return json.loads(r.read())[node_type]


class G:
    """Tiny UI-format workflow builder."""

    def __init__(self, name):
        self.name = name
        self.nodes = []
        self.links = []
        self.next_link = 1
        self.schemas = {}

    def schema(self, t):
        if t not in self.schemas:
            self.schemas[t] = oi(t)
        return self.schemas[t]

    def add(self, node_id, ntype, title, pos, widgets, size=None, mode=0):
        if ntype == "MarkdownNote":
            node = {"id": node_id, "type": ntype, "pos": pos,
                    "size": size or [700, 420], "flags": {},
                    "order": len(self.nodes), "mode": mode,
                    "inputs": [], "outputs": [], "properties": {},
                    "widgets_values": widgets}
            if title:
                node["title"] = title
            self.nodes.append(node)
            return node
        s = self.schema(ntype)
        inputs = []
        # native sockets: declared inputs whose type is a socket type
        order = list(s["input"].get("required", {}).items()) + \
            list(s["input"].get("optional", {}).items())
        socket_types = {"LATENT", "MODEL", "CLIP", "VAE", "CONDITIONING",
                        "IMAGE", "AUDIO", "VIDEO", "NOISE", "GUIDER",
                        "SAMPLER", "SIGMAS", "STRING", "INT", "BOOLEAN"}
        for iname, spec in order:
            if isinstance(spec, list):
                itype = "COMBO" if isinstance(spec[0], list) else spec[0]
            else:
                itype = spec
            if itype in socket_types:
                inputs.append({"name": iname, "type": itype, "link": None})
        outputs = []
        for i, oname in enumerate(s.get("output_name", s.get("output", []))):
            outputs.append({"name": oname,
                            "type": s["output"][i],
                            "links": [], "slot_index": i})
        node = {"id": node_id, "type": ntype, "pos": pos,
                "size": size or [300, 200], "flags": {}, "order": len(self.nodes),
                "mode": mode, "inputs": inputs, "outputs": outputs,
                "properties": {"cnr_id": "", "ver": "", "Node name for S&R": ntype},
                "widgets_values": widgets}
        if title:
            node["title"] = title
        self.nodes.append(node)
        return node

    def link(self, src_id, src_slot, dst_id, dst_name, dst_type):
        n = {x["id"]: x for x in self.nodes}
        # find or create the dst input entry (converted widgets included)
        entry = next((i for i in n[dst_id]["inputs"]
                     if i["name"] == dst_name), None)
        if entry is None:
            entry = {"name": dst_name, "type": dst_type, "link": None,
                     "widget": {"name": dst_name}}
            n[dst_id]["inputs"].append(entry)
        lid = self.next_link
        self.next_link += 1
        entry["link"] = lid
        n[src_id]["outputs"][src_slot]["links"].append(lid)
        self.links.append([lid, src_id, src_slot, dst_id,
                           n[dst_id]["inputs"].index(entry), dst_type])
        return lid

    def dump(self, path):
        data = {"last_node_id": max(n["id"] for n in self.nodes),
                "last_link_id": self.next_link - 1,
                "nodes": self.nodes, "links": self.links,
                "groups": [], "config": {}, "extra": {},
                "version": 0.4}
        with open(path, "w") as f:
            json.dump(data, f, indent=1)
        print("wrote", path, len(self.nodes), "nodes,", len(self.links), "links")


def build(note_text, with_preview, fname, chain_name):
    g = G(fname)
    A = g.add
    # shared loaders (left column)
    A(1, "UNETLoader", "H3 model (int8)", [-1400, 300],
      ["minimax_h3_fl2va_pruned_int8_convrot.safetensors", "default"], [320, 100])
    A(2, "CLIPLoader", "H3 text encoder", [-1400, 450],
      ["qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "minimax", "default"], [320, 120])
    A(3, "VAELoader", "video VAE", [-1400, 630],
      ["minimax_h3_video_vae_fp16.safetensors"], [320, 80])
    A(4, "VAELoader", "audio VAE", [-1400, 750],
      ["minimax_h3_audio_vae_fp32.safetensors"], [320, 80])
    # controls panel
    A(10, "H3ChainControls", "CHAIN CONTROLS", [-1400, 60],
      [chain_name, 0, True, True, True, 3, "checkpoint chain"], [340, 300])
    # conditioning
    A(11, "MiniMaxH3ImageToVideo", "segment prompt (edit per clip)", [-1000, 260],
      [PROMPT, W, H, FRAMES], [420, 520])
    # chain plumbing
    A(16, "H3LoadEndingLatent", "load chain tail", [-520, 560],
      ["", False, "", 0], [320, 200])
    A(17, "H3ContinueFromLatent", "pin ending at head", [-130, 460],
      [True, True], [320, 180])
    # sampling
    A(12, "RandomNoise", "", [-520, 60], [42, "fixed"], [200, 100])
    A(13, "KSamplerSelect", "", [-520, 220], ["res_multistep"], [220, 80])
    A(14, "BasicScheduler", "", [-270, 60], ["simple", 20, 1.0], [220, 120])
    A(15, "BasicGuider", "", [80, 60], [], [220, 100])
    A(18, "SamplerCustomAdvanced", "", [330, 260], [], [280, 120])
    # extract + save
    A(19, "H3ExtractEndingLatent", "", [700, 420], [3], [280, 120])
    A(20, "H3SaveEndingLatent", "save chain checkpoint", [1030, 420],
      [chain_name, False, True], [300, 160])
    # decode + trim + save
    A(21, "VAEDecode", "", [700, 60], [], [220, 80])
    A(22, "VAEDecodeAudio", "", [700, 180], [], [220, 80])
    A(23, "H3TrimClipHead", "auto-trim replayed head", [980, 120],
      [0, 24.0], [300, 160])
    A(24, "CreateVideo", "", [1330, 120], [24.0, "auto", "sRGB", "none"],
      [220, 120])
    A(25, "SaveVideo", "", [1600, 120],
      ["video/h3lc_" + ("branch" if with_preview else "basic"), "auto", "auto"],
      [300, 120])
    if with_preview:
        A(27, "PreviewAny", "which checkpoint did this run use?", [90, 560],
          [""], [320, 120])
    note = A(26, "MarkdownNote", "", [-1400, 950], [note_text], [700, 420])
    note["size"] = [860, 460]

    L = g.link
    # controls -> chain nodes
    L(10, 0, 20, "filename", "STRING")
    L(10, 0, 16, "chain_name", "STRING")
    L(10, 1, 16, "start_at", "INT")
    L(10, 2, 17, "use_tail", "BOOLEAN")
    L(10, 3, 17, "pin_audio", "BOOLEAN")
    L(10, 4, 16, "allow_missing", "BOOLEAN")
    L(10, 5, 19, "slices", "INT")
    L(10, 6, 20, "update_head", "BOOLEAN")
    L(10, 7, 20, "overwrite", "BOOLEAN")
    # conditioning + chain
    L(2, 0, 11, "clip", "CLIP")
    L(3, 0, 11, "vae", "VAE")
    L(16, 0, 17, "tail", "LATENT")
    L(11, 1, 17, "latent", "LATENT")
    # sampling
    L(1, 0, 14, "model", "MODEL")
    L(1, 0, 15, "model", "MODEL")
    L(11, 0, 15, "conditioning", "CONDITIONING")
    L(12, 0, 18, "noise", "NOISE")
    L(13, 0, 18, "sampler", "SAMPLER")
    L(14, 0, 18, "sigmas", "SIGMAS")
    L(17, 0, 18, "latent_image", "LATENT")
    # extract + save
    L(18, 0, 19, "latent", "LATENT")
    L(19, 0, 20, "latent", "LATENT")
    # decode + trim
    L(18, 0, 21, "samples", "LATENT")
    L(3, 0, 21, "vae", "VAE")
    L(18, 0, 22, "samples", "LATENT")
    L(4, 0, 22, "vae", "VAE")
    L(21, 0, 23, "images", "IMAGE")
    L(22, 0, 23, "audio", "AUDIO")
    L(17, 1, 23, "trim_frames", "INT")
    L(23, 0, 24, "images", "IMAGE")
    L(23, 1, 24, "audio", "AUDIO")
    L(24, 0, 25, "video", "VIDEO")
    if with_preview:
        L(16, 1, 27, "source", "*")
    g.dump(os.path.join(OUT, "workflows", fname))


if __name__ == "__main__":
    build(NOTE_RUN, False, "basic_continuation.json", "h3lc_basic_chain")
    build(NOTE_BRANCH, True, "checkpoint_branching.json", "h3lc_branch_chain")
