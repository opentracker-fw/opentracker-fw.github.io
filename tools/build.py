#!/usr/bin/env python3
"""Regenerate the generated parts of the site.

The site itself is static: GitHub Pages serves the committed files as they are. This
script only rewrites the blocks between <!-- GEN:name --> and <!-- /GEN:name --> markers
and writes assets/data.js. Run it after a profile, a module or a release asset changes:

    python3 -I tools/build.py --profiles ../ReversedPolytracker-3x/reimpl/profiles \
                              --assets ../opentracker-fw.github.io-assets \
                              [--stage-from ../ReversedPolytracker/releases [--tester-zip ZIP]]

--profiles  the firmware's reimpl/profiles directory (the *.toml build profiles)
--assets    the staged release assets, one folder per tag with a SHA256SUMS file
--stage-from  re-stage the 3.0 preview images and patch zips from the release folders first
              (each folder's own SHA256SUMS is checked, a new combined one is written)
"""

import argparse
import html
import json
import os
import re
import sys
import tomllib

ORG = "opentracker-fw"
SITE_REPO = f"{ORG}.github.io"
DL = f"https://github.com/{ORG}/{SITE_REPO}/releases/download"
REPO = {
    "synths": f"https://github.com/{ORG}/opentracker-synths/tree/main",
    "fx": f"https://github.com/{ORG}/opentracker-fx/tree/main",
}

STABLE_TAG = "v2.2.8"
STABLE_VERSION = "2.2.8"
STABLE_IMAGE = "PolyendTrackerOTv228.ptf"
STABLE_DATE = "2026-11-16"
PREV_STABLE_TAG = "v2.2.6"
# One or two sentences for downloads.html: what is new in the stable release (HTML).
STABLE_NEWS = ("<strong>synth presets and the Z FX</strong>, a new sample filter, faster opening of projects with "
               "long streamed instruments, Play / Stop in the file browsers and fewer CPU overloads on heavy synth steps "
               "(2.2.7 and 2.2.8).")
PREVIEW_VERSION = "3.0.0 preview 5"
FW_REPO = f"https://github.com/{ORG}/opentracker"
PREVIEW_TAG = "v3.0.0-preview5"
# The previous preview keeps its section on downloads.html.
PREV_PREVIEW_TAG = "v3.0.0-preview4"
# Older previews that keep their sections too (generated file tables and notes), newest first.
OLDER_PREVIEW_TAGS = ("v3.0.0-preview3", "v3.0.0-preview2")
# The four flavour images stay on the first preview's release (previews 2 to 5 are the Full image only).
FLAVOUR_TAG = "v3.0.0-preview"
FLAVOUR_VERSION = "3.0.0 preview"

# The firmware, synths and fx repos are private for now. While this is False the site
# shows no links to them: no "Code" footer column, no module "Source" rows, no profile or
# branch links, and bug reports go to the site repo's issue tracker.
PUBLIC_REPOS = False
ISSUES = f"{FW_REPO}/issues" if PUBLIC_REPOS else f"https://github.com/{ORG}/{SITE_REPO}/issues"
# The public 2.x source that people can fork.
CONTRIBUTE = "https://github.com/sandlbn/polyend-tracker-re/tree/v2"

# The published 3.0 images. Mini (m), No-FM (n), full (v) and core (c) are not published.
IMAGES = [
    ("a", "classic", "Classic", "Analog-style synths: acid, poly pads, mono basses and leads."),
    ("i", "idm", "IDM", "FM, wavetable FM, drums and acid."),
    ("t", "techno", "Techno", "T-Type drums, acid, basses and stabs, drive / bitcrush and a tempo-synced echo."),
    ("r", "retro", "Retro", "Chip-style synths: 8-bit computer and handheld voices, buzz tones, console FM and a chip DAC on the mix."),
]

# One-line vibe per flavour (home page boxes) and the order they are shown in.
VIBE = {
    "techno": "Concrete, strobes and a kick that doesn't stop: drums, acid, drive and a tempo-synced echo.",
    "idm": "Broken grids and bent FM: wavetables, four-operator FM, drums and acid.",
    "classic": "Warm and analog in style: poly pads, mono basses, duophonic leads and tape.",
    "retro": "Blips, buzz and fast arps: four chip-style synths, a chip DAC on the mix and a tempo-synced echo.",
    "mini": "The five Mini synths, so every Mini project plays.",
    "nofm": "Every synth but the FM ones, with both drum synths.",
}
FEATURED = ["techno", "idm", "classic", "retro"]

# A few words per flavour for the four cards above the fold on the home page.
SHORT = {
    "techno": "Drums, acid, drive and echo.",
    "idm": "FM, wavetable FM and drums.",
    "classic": "Analog-style synths.",
    "retro": "Chip-style synths.",
}

# The motif: one 16-step pattern per flavour, four rows, drawn as small lit steps.
# "x" a step, "-" holds the step before it (drawn as one long bar), "." empty.
PATTERNS = {
    "techno": ["x...x...x...x...", "..x...x...x...x.", "....x.......x...", "x.xx.x..x.x.xx.x"],
    "idm": ["x..x.x....xx.x..", "...x..x.x......x", ".x....xxx..x....", "x.......x.x..x.x"],
    "classic": ["x-------........", "....x-------x---", "x---x---x---x---", "........x-------"],
    "retro": ["...x...x...x...x", "..x...x...x...x.", ".x...x...x...x..", "x...x...x...x..."],
}

# Per-flavour section on the home page: short feature cards and simulator screenshots
# (assets/shots/*.png, 800x480, taken with the headless simulator built for that profile).
TAGLINE = {
    "techno": "Built for the warehouse.",
    "idm": "Built for the bedroom lab.",
    "classic": "Built for the studio wall of knobs.",
    "retro": "Built for the arcade.",
}
FEATURES = {
    "techno": [
        ("T-Type drums", "One patch is a whole kit: kick, snare, clap, three toms, rim, cowbell, hats, crash and ride, each drum with three Characters."),
        ("Dirt", "Drive and bitcrush on the whole mix: four shapers, bits, sample rate, tone."),
        ("Echo", "A dub echo locked to the song tempo, with ping-pong and duck."),
        ("Acid and stabs", "ACD, FAT, JU6 and D-Type for basses, leads and chords."),
    ],
    "idm": [
        ("WTFM", "Two-operator wavetable FM with three feedback paths: e-pianos, bells, mallets."),
        ("FM4", "Four operators, 8 algorithms, an envelope per operator."),
        ("PERC", "A drum machine with one drum per note and tunable toms."),
        ("Chorus and Tape", "A stereo chorus and a tape stage on the whole mix."),
    ],
    "classic": [
        ("CS-Type", "Two layers per note, each with its own filters and envelopes; Touch and Ribbon on the macros."),
        ("A-Type", "Duophonic: two oscillators, hard sync, ring mod, sample & hold."),
        ("D-Type", "Three oscillators into a filter that whistles on its own."),
        ("JU6", "A poly with a built-in stereo chorus, saved in every patch."),
    ],
    "retro": [
        ("8-Type", "Three oscillators with ring, sync and the combined waves into a 12 dB multimode filter: leads, basses, chords."),
        ("Hand-Type", "Pulse with sweep, a 4-bit wave or noise, one channel per patch, or a whole drum kit by note."),
        ("B-Type and Arc-Type", "Buzz tones from polynomial counters, and four-operator FM with looping envelopes."),
        ("LoFi", "The mix through a small chip's output: bits, sample rate, uneven DAC steps and a speaker."),
    ],
}
SHOTS = {
    "techno": [
        ("techno-ttype-edit.png", "T-Type: Edit Patch on the kick of OT Kit Deep Boom"),
        ("techno-ttype-kits.png", "Twelve T-Type kits in Load Patch"),
        ("techno-dirt.png", "Dirt on the whole mix (Shift + Master)"),
        ("techno-echo.png", "Echo, synced to the song tempo"),
    ],
    "idm": [
        ("idm-wtfm-edit.png", "WTFM: the two operators of OT Crystal Pad"),
        ("idm-fm4-edit.png", "FM4: Edit Patch, with the four operators, LFO and Global sections"),
        ("pattern-editor.png", "The pattern editor playing an IDM test song"),
    ],
    "classic": [
        ("classic-cstype-edit.png", "CS-Type: layer I oscillator of OT Film Pad"),
        ("classic-atype-edit.png", "A-Type: oscillator 1 of OT Lead 2-Osc"),
        ("classic-dtype-edit.png", "D-Type: oscillator 1 of OT Growl Bass"),
    ],
    "retro": [
        ("retro-eight-edit.png", "8-Type: oscillator 1 of OT Chip Lead"),
        ("retro-arc-edit.png", "Arc-Type: operator 1 of OT Loop Buzz Pad, with a looping envelope"),
        ("retro-hand-edit.png", "Hand-Type: the pulse channel of OT Pulse Lead"),
        ("retro-lofi.png", "LoFi on the whole mix (Shift + Master)"),
    ],
}

# Module facts for the site. The repo folder must match the profile's path.
# patches: patch count in the 3.0.0 preview pack (Patches/<folder>/), None for effects.
MODULES = {
    "ACD1": dict(name="ACD", kind="synth", repo="synths", folder="modules/acd", patches=12,
                 desc="Acid bass and lead: a 24 dB and a ladder-style filter and glide, mono or poly."),
    "FAT1": dict(name="FAT", kind="synth", repo="synths", folder="modules/fat", patches=8,
                 desc="A stack of detuned saws for wide pads, leads and basses."),
    "VAP1": dict(name="VAP", kind="synth", repo="synths", folder="modules/vap", patches=16,
                 desc="Virtual-analog poly: morphing oscillators, hard sync, 15 filter types and a 6-slot modulation matrix."),
    "PRC1": dict(name="PERC", kind="synth", repo="synths", folder="modules/perc", patches=16,
                 desc="Drum machine with one drum per note: kick, snare, hats, cymbal, perc and tunable toms."),
    "WTF1": dict(name="WTFM", kind="synth", repo="synths", folder="modules/wtfm", patches=30,
                 desc="Two-operator wavetable FM with three feedback paths: electric pianos, clav, bells, mallets, basses and pads."),
    "FM4S": dict(name="FM4", kind="synth", repo="synths", folder="modules/fm4", patches=0,
                 desc="Four-operator FM: 8 algorithms, feedback, an envelope per operator and an LFO."),
    "JU6S": dict(name="JU6", kind="synth", repo="synths", folder="modules/ju6", patches=12,
                 desc="Poly synth in the style of the classic early-1980s polysynths: saw and pulse with PWM, sub oscillator, noise, "
                      "4-position high-pass, resonant 24 dB low-pass and a built-in stereo chorus (Off, I, II) per slot."),
    "DTY1": dict(name="D-Type", kind="synth", repo="synths", folder="modules/dtype", patches=12,
                 desc="Mono synth in the style of the classic three-oscillator synths of the 1970s: three oscillators, white or pink noise, "
                      "mixer feedback, a self-oscillating 24 dB low-pass, two contours, glide and a mod wheel."),
    "CST1": dict(name="CS-Type", kind="synth", repo="synths", folder="modules/cstype", patches=12,
                 desc="Polysynth in the style of the big two-layer polysynths of the late 1970s: two layers per note, each with its own "
                      "oscillators, filters and envelopes; ring modulator, Brilliance, Touch and Ribbon."),
    "ATY1": dict(name="A-Type", kind="synth", repo="synths", folder="modules/atype", patches=47,
                 desc="Two-oscillator synth in the style of the semi-modular duophonic synths of the 1970s: hard sync, ring modulator or noise, "
                      "sample & hold, 24 or 12 dB low-pass, Keyboard Duo and note priority."),
    "TTY1": dict(name="T-Type", kind="synth", repo="synths", folder="modules/ttype", patches=12,
                 desc="Drum synth in the classic analog drum machine style. One patch is one kit: kick, snare, clap, three toms, rim, "
                      "cowbell, hats, crash and ride, each drum with three Characters and its own sends."),
    "8TY1": dict(name="8-Type", kind="synth", repo="synths", folder="modules/eight", patches=12,
                 desc="Chip-style synth in the style of the 8-bit home computers of the early 1980s: three oscillators (triangle, saw, "
                      "pulse with PWM, noise and the combined waves) with ring and sync, a 12 dB multimode filter with 16 resonance "
                      "steps, Grit, a 16-step ADSR and the CHIP arp, vibrato and slide."),
    "HND1": dict(name="Hand-Type", kind="synth", repo="synths", folder="modules/hand", patches=12,
                 desc="Chip-style synth in the style of a 4-channel handheld console: one patch is one channel (pulse with duty, "
                      "sweep and a second pulse; a 32-step 4-bit wave; or noise) or a whole drum kit by note, with a stepped "
                      "4-bit envelope, Length and the CHIP arp, vibrato and slide."),
    "BTY1": dict(name="B-Type", kind="synth", repo="synths", folder="modules/btype", patches=12,
                 desc="Chip-style synth in the style of the 8-bit computers with polynomial counters: a clock and a divider "
                      "(Free, Coarse or Fine tuning), the buzz distortions, a second channel a few divider steps away, the "
                      "high-pass pair, a 4-bit ADSR and the CHIP arp, vibrato and slide."),
    "ARC1": dict(name="Arc-Type", kind="synth", repo="synths", folder="modules/arc", patches=12,
                 desc="Four-operator FM in the style of the home consoles of the late 1980s: eight algorithms, feedback, "
                      "envelopes that can loop, an LFO, a 9-bit DAC with a ladder character, an Aux square or noise voice "
                      "and the CHIP arp and slide."),
    # full=True: a card synth of the Full image only, in none of the four flavours.
    "1TY1": dict(name="1-Type", kind="synth", repo="synths", folder="modules/onetype", patches=12, full=True,
                 desc="Two-oscillator synth in the style of a classic freeware softsynth: sync, ring and FM, a locked sub, detune, "
                      "five filter types (LP12, LP24, HP12, BP12, LPDL), a mod envelope and two LFOs that can follow the tempo. "
                      "Converted .sy1 patches play on it (tools/sy1_to_patch)."),
    "VTY1": dict(name="V-Type", kind="synth", repo="synths", folder="modules/vtype", patches=12, full=True,
                 desc="Swarm-oscillator virtual analog synth: up to seven detuned saws and a second oscillator with sync and ring "
                      "into two filters, with Drive (Soft, Hard, Fold) between them in four routings (Single, Serial, Parallel, "
                      "Split), two LFOs and a four-slot mod matrix."),
    "6TY1": dict(name="6-Type", kind="synth", repo="synths", folder="modules/sixtype", patches=12, full=True,
                 desc="Six-operator FM: 32 algorithms, six operators with their own envelopes, a pitch envelope and an LFO. "
                      "Plays your .syx voice dumps (32-voice banks and single voices) from Patches/6TYPE, with Brightness, "
                      "Feedback, Attack, Release, LFO Depth and Detune on top of the voice."),
    "TAPE": dict(name="Tape", kind="effect", repo="fx", folder="modules/tape", patches=None,
                 desc="Tape on the whole mix: drive (saturation), head-loss high cut, wow, flutter and mix."),
    "CHOR": dict(name="Chorus", kind="effect", repo="fx", folder="modules/chorus", patches=None,
                 desc="Stereo chorus on the whole mix: rate, depth, width and mix."),
    "BBDC": dict(name="BBD Chorus", kind="effect", repo="fx", folder="modules/bbd", patches=None,
                 desc="Bucket-brigade style stereo chorus: Mode I, II or I+II, mix, width and tone."),
    "DIRT": dict(name="Dirt", kind="effect", repo="fx", folder="modules/dirt", patches=None,
                 desc="Drive and bitcrush on the whole mix: Soft, Hard, Fold and Asym shapers, Bits 4-16, sample-rate reduction, tone and mix."),
    "ECHO": dict(name="Echo", kind="effect", repo="fx", folder="modules/echo", patches=None,
                 desc="Dub-style echo that follows the song tempo: 1/32 to 1/2 with dotted and triplet times, feedback, low cut, tone, "
                      "ping-pong, duck and mix."),
    "LOFI": dict(name="LoFi", kind="effect", repo="fx", folder="modules/lofi", patches=None,
                 desc="The whole mix through a small chip's output: Bits 4-15, a sample-and-hold Rate down to 4 kHz, Ladder "
                      "(uneven DAC steps), Speaker (TV, Handheld, Monitor), Mono and mix."),
    "PHSR": dict(name="Phaser", kind="effect", repo="fx", folder="modules/phaser", patches=None,
                 desc="Synth insert: Classic (4 stages, a warm sweep that lingers low) or 80s (8 stages, deep and wide), "
                      "rate, depth, feedback, stereo spread and mix."),
    "TREM": dict(name="Tremolo", kind="effect", repo="fx", folder="modules/tremolo", patches=None,
                 desc="Synth insert: level, pan (constant power) or both, rate 0.1-20 Hz, depth and shape (sine, triangle, "
                      "square with soft edges)."),
    "CRSH": dict(name="Bitcrush", kind="effect", repo="fx", folder="modules/bitcrush", patches=None,
                 desc="Synth insert: hard or soft clip, crush from 16 down to 4 bits, sample-rate reduction (hold 1-32) and mix."),
    # builtin=True with full=True: built into the Full image (no card file).
    "ODST": dict(name="Overdrive and Distortion", kind="effect", repo="fx", folder="modules/overdrive", patches=None,
                 full=True, builtin=True,
                 desc="Two synth inserts. Overdrive: the highs into a soft clip, the lows clean (Tight, Full, Fat). "
                      "Distortion: the lows cut before a hard clip (Crunch, Scoop, Lead). Drive, tone, level and mix."),
    "FILT": dict(name="Filter", kind="effect", repo="fx", folder="modules/filter", patches=None, full=True, builtin=True,
                 desc="Synth insert: a resonant low-, band- or high-pass filter, cutoff 40 Hz-16 kHz, moved by an LFO or by "
                      "the slot's own level (an auto-wah)."),
    "COMP": dict(name="Compressor", kind="effect", repo="fx", folder="modules/compressor", patches=None, full=True,
                 builtin=True,
                 desc="Synth insert: Clean, Punch or Glue, threshold, ratio 1-20, attack, release and make-up gain."),
    "RING": dict(name="Ring Mod and Wavefold", kind="effect", repo="fx", folder="modules/ringfold", patches=None,
                 full=True, builtin=True,
                 desc="Two synth inserts. Ring Mod: the sound times a sine, triangle or square wave (2 Hz-4.1 kHz), with "
                      "stereo spread and AM. Wavefold: loud parts of the wave fold back, with bias, tone, level and mix."),
}

ASSET_DESC = {
    "PolyendTrackerOTv228.ptf": "Firmware image 2.2.8",
    "OpenTracker-2.2.8-Patches.zip": "Preset pack: 82 patches (ACD, FAT, VAP, WTFM, PERC)",
    "OpenTracker-2.2.8-Projects.zip": "Test songs: copy to /Projects",
    "OpenTracker-2.2.8-Themes.zip": "12 example colour themes, unzip to the card",
    "OpenTracker-2.2.8-Manual.pdf": "User manual for 2.2.8",
    "OpenTracker-3.0.0-Manual.pdf": "User manual for 3.0: what changed since 2.x, the Full image and its card synths",
    "PolyendTrackerOTv300.ptf": "Full image: every synth, five built in and ten from the card",
    "Modules-3.0.0.zip": "Card synths and card effects for the Full image: copy its Modules folder to the card",
    "Patches-3.0.0.zip": "Patches for the Full image: all fifteen synths",
    "SHA256SUMS": "Checksums of every file in this release",
}
# Descriptions that differ in a later preview (the older releases keep the ones above).
ASSET_DESC_BY_TAG = {
    "v3.0.0-preview5": {
        "PolyendTrackerOTv300.ptf": "Full image: every synth, five built in and thirteen from the card, and eleven synth inserts",
        "Modules-3.0.0.zip": "Card synths and card effects for the Full image (thirteen synths, three effects) and 6-Type's "
                             "licence files: copy its Modules folder to the card",
        "Patches-3.0.0.zip": "Patches for the Full image: 273 patches for all eighteen synths",
        "OpenTracker-3.0.0-Manual.pdf": "User manual for 3.0: what changed since 2.x, the Full image, its card synths, "
                                        "the synth inserts and the inserts in the Sample Editor",
    },
    "v3.0.0-preview4": {
        "PolyendTrackerOTv300.ptf": "Full image: every synth, five built in and thirteen from the card",
        "Modules-3.0.0.zip": "Card synths and card effects for the Full image (thirteen synths, three effects) and 6-Type's "
                             "licence files: copy its Modules folder to the card",
        "Patches-3.0.0.zip": "Patches for the Full image: 273 patches for all eighteen synths",
        "OpenTracker-3.0.0-Manual.pdf": "User manual for 3.0: what changed since 2.x, the Full image, its card synths, "
                                        "1-Type, V-Type and 6-Type",
    },
    "v3.0.0-preview3": {
        "PolyendTrackerOTv300.ptf": "Full image: every synth, five built in and twelve from the card",
        "Modules-3.0.0.zip": "Card synths and card effects for the Full image (twelve synths, three effects): copy its Modules folder to the card",
        "Patches-3.0.0.zip": "Patches for the Full image: 261 patches for all seventeen synths",
        "OpenTracker-3.0.0-Manual.pdf": "User manual for 3.0: what changed since 2.x, the Full image, its card synths, 1-Type and V-Type",
    },
}


def esc(s):
    return html.escape(str(s), quote=True)


def module_path(mod_id, path):
    """Map a profile path to (repo, folder)."""
    if path.startswith("../opentracker-fx/"):
        return "fx", path[len("../opentracker-fx/"):]
    return "synths", path


def load_profiles(pdir):
    images = []
    for variant, prof, label, blurb in IMAGES:
        with open(os.path.join(pdir, prof + ".toml"), "rb") as f:
            t = tomllib.load(f)
        if t.get("variant") != variant or t.get("name") != prof:
            sys.exit(f"{prof}.toml: expected variant {variant}")
        mods = []
        for m in t.get("modules", []):
            mid = m["id"]
            if mid not in MODULES:
                sys.exit(f"{prof}.toml: unknown module {mid}: add it to MODULES")
            repo, folder = module_path(mid, m["path"])
            info = MODULES[mid]
            if (repo, folder) != (info["repo"], info["folder"]):
                sys.exit(f"{prof}.toml: {mid} path {m['path']} does not match {info['repo']}/{info['folder']}")
            mods.append(mid)
        images.append(dict(variant=variant, profile=prof, name=label, blurb=blurb,
                           file=f"PolyendTrackerOT{variant}300.ptf",
                           patches=f"Patches-{prof}-3.0.0.zip", modules=mods))
    return images


def read_sums(adir, tag):
    p = os.path.join(adir, tag, "SHA256SUMS")
    rows = []
    with open(p) as f:
        for line in f:
            h, name = line.split(None, 1)
            name = name.strip().lstrip("*")
            rows.append((name, h, os.path.getsize(os.path.join(adir, tag, name))))
    rows.append(("SHA256SUMS", None, os.path.getsize(p)))
    return rows


def size_str(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} MB"
    if n >= 1000:
        return f"{n / 1000:.1f} KB"
    return f"{n} B"


def asset_table(tag, rows, images):
    by_file = {i["file"]: f"{i['name']} image" for i in images}
    by_file.update({i["patches"]: f"Patches for the {i['name']} image" for i in images})
    out = ['<div class="table-wrap"><table class="stack">',
           f'<caption>Assets of release <code>{esc(tag)}</code></caption>',
           '<thead><tr><th scope="col">File</th><th scope="col">What it is</th>'
           '<th scope="col">Size</th><th scope="col">SHA256</th></tr></thead><tbody>']
    for name, h, size in rows:
        what = ASSET_DESC_BY_TAG.get(tag, {}).get(name) or ASSET_DESC.get(name) or by_file.get(name, "")
        if not what and name.endswith(".zip"):
            what = "Tester zip: the images, all their patches and the README in one file"
        out.append(
            f'<tr><th scope="row"><a href="{DL}/{esc(tag)}/{esc(name)}">{esc(name)}</a></th>'
            f'<td data-label="What it is">{esc(what)}</td><td class="num" data-label="Size">{size_str(size)}</td>'
            f'<td class="sha" data-label="SHA256">{esc(h) if h else "&mdash;"}</td></tr>')
    out.append("</tbody></table></div>")
    return "\n".join(out)


def image_rows(images):
    out = []
    for im in sorted(images, key=lambda i: FEATURED.index(i["profile"])):
        syn = ", ".join(MODULES[m]["name"] for m in im["modules"] if MODULES[m]["kind"] == "synth")
        fx = ", ".join(MODULES[m]["name"] for m in im["modules"] if MODULES[m]["kind"] == "effect")
        out.append(
            f'<tr data-variant="{im["variant"]}" id="image-{im["profile"]}">'
            f'<th scope="row"><span class="key" aria-hidden="true">{im["variant"]}</span> {esc(im["name"])}</th>'
            f'<td data-label="File"><a href="{DL}/{FLAVOUR_TAG}/{im["file"]}"><code>{im["file"]}</code></a></td>'
            f'<td data-label="Synths">{esc(syn)}</td>'
            f'<td data-label="Effects">{esc(fx)}</td>'
            f'<td data-label="For">{esc(im["blurb"])}</td>'
            f'<td data-label="Patches"><a href="{DL}/{FLAVOUR_TAG}/{im["patches"]}">{im["patches"]}</a></td></tr>')
    return "\n".join(out)


def module_cards(images, kind):
    out = []
    for mid, m in MODULES.items():
        if m["kind"] != kind:
            continue
        ims = [i for i in images if mid in i["modules"]]
        if not ims and not m.get("full"):
            continue  # in no released image
        chips = "".join(
            f'<li><a href="images.html#get-{i["profile"]}"><span class="key small" aria-hidden="true">{i["variant"]}</span> {esc(i["name"])}</a></li>'
            for i in ims)
        if m.get("full"):
            where = "built in" if m.get("builtin") else "card"
            chips += f'<li><a href="index.html#download"><span class="key small" aria-hidden="true">v</span> Full ({where})</a></li>'
        if m["patches"] is None:
            patches = "none (an effect)"
        elif m["patches"] == 0:
            patches = "none yet: start from Init"
        else:
            patches = f'{m["patches"]} {"kits" if mid == "TTY1" else "patches"}'
        url = f'{REPO[m["repo"]]}/{m["folder"]}'
        repo_name = "opentracker-synths" if m["repo"] == "synths" else "opentracker-fx"
        source = f'\n    <dt>Source</dt><dd><a href="{url}">{repo_name}/{m["folder"]}</a></dd>' if PUBLIC_REPOS else ""
        tag = '<span class="tag fx">effect</span>' if kind == "effect" else '<span class="tag">synth</span>'
        out.append(f'''<article class="panel module" id="mod-{mid.lower()}">
  <div class="card-head"><h3>{esc(m["name"])}</h3>{tag}</div>
  <div class="sub">module id {mid}</div>
  <p>{esc(m["desc"])}</p>
  <dl class="meta">
    <dt>Images</dt><dd><ul class="chips">{chips}</ul></dd>
    <dt>Patches</dt><dd>{esc(patches)}</dd>{source}
  </dl>
</article>''')
    return "\n".join(out)


DL_ICON = ('<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">'
           '<path d="M12 3v12m0 0-5-5m5 5 5-5M4 19h16" fill="none" stroke="currentColor" stroke-width="2.4" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def steps_svg(rows, cls="steps", cell=6, gap=3):
    """A pattern as a little step grid: lit steps as squares, held notes as one bar."""
    cols = len(rows[0])
    pitch = cell + gap
    w, h = cols * pitch - gap, len(rows) * pitch - gap
    off, on = [], []
    for r, row in enumerate(rows):
        y = r * pitch
        c = 0
        while c < cols:
            n = 1
            if row[c] == "x":
                while c + n < cols and row[c + n] == "-":
                    n += 1
                on.append(f"M{c * pitch} {y}h{n * pitch - gap}v{cell}h-{n * pitch - gap}z")
            else:
                off.append(f"M{c * pitch} {y}h{cell}v{cell}h-{cell}z")
            c += n
    return (f'<svg class="{cls}" viewBox="0 0 {w} {h}" aria-hidden="true" focusable="false">'
            f'<path class="s0" d="{"".join(off)}"/><path class="s1" d="{"".join(on)}"/></svg>')


def hero_art():
    """The hero motif: eight rows of 16 steps, the four flavour patterns two rows each,
    lit steps flash as a playhead passes (CSS; still with reduced motion)."""
    rows = []
    for p in ("techno", "idm", "classic", "retro"):
        rows += PATTERNS[p][:2] if p != "classic" else PATTERNS[p][1:3]
    cell, gap = 20, 8
    pitch = cell + gap
    cols = 16
    w, h = cols * pitch - gap, len(rows) * pitch - gap
    out = [f'<rect class="ph" x="-4" y="-4" width="{cell + 8}" height="{h + 8}" rx="4"/>']
    for r, row in enumerate(rows):
        y = r * pitch
        for c in range(cols):
            cls = "s1" if row[c] == "x" else ("s2" if row[c] == "-" else "s0")
            out.append(f'<rect class="{cls}" style="--c:{c}" x="{c * pitch}" y="{y}" width="{cell}" height="{cell}" rx="3"/>')
    return (f'<svg class="hero-grid" viewBox="-4 -4 {w + 8} {h + 8}" aria-hidden="true" focusable="false">'
            + "".join(out) + "</svg>")


def file_html(fname, variant=None):
    """The image name, with the flavour letter (position 16) marked so it stands out."""
    if variant and len(fname) == 24 and fname[16] == variant:
        return f'{fname[:16]}<b class="vchar">{variant}</b>{fname[17:]}'
    return fname


def dl_button(url, label, fname, size, extra_cls="", variant=None):
    return f'''<a class="dl{extra_cls}" href="{url}">
      <span class="dl-top">{DL_ICON} {label}</span>
      <span class="dl-file">{file_html(fname, variant)}</span>
      <span class="dl-meta">{size_str(size)} &middot; copy to <code>/Firmware</code>, keep the name</span>
    </a>'''


def mods(im, kind):
    return [m for m in im["modules"] if MODULES[m]["kind"] == kind]


def names(mids):
    return ", ".join(esc(MODULES[m]["name"]) for m in mids)


def hero_card(im):
    """One of the four cards above the fold: letter, name, a few words, the motif."""
    p, v = im["profile"], im["variant"]
    return f'''<li><a class="fcard" href="#get-{p}">
  <span class="fcard-top"><span class="key" aria-hidden="true">{v}</span>{steps_svg(PATTERNS[p])}</span>
  <span class="fcard-name">{esc(im["name"])}</span>
  <span class="fcard-words">{esc(SHORT[p])}</span>
</a></li>'''


def hero_dl(sizes):
    return f'''<a class="cta" href="{DL}/{STABLE_TAG}/{STABLE_IMAGE}">{DL_ICON}<span>Download {STABLE_VERSION}</span></a>
        <p class="cta-meta">Stable &middot; <span class="mono">{STABLE_IMAGE}</span> &middot; {size_str(sizes[STABLE_IMAGE])}
        &middot; <a href="#stable">What is in it</a></p>'''


def flavour_card(im, sizes, dates, level=3):
    """A flavour card for images.html (the picker lights these up)."""
    p, v = im["profile"], im["variant"]
    url = f"{DL}/{FLAVOUR_TAG}/{im['file']}"
    purl = f"{DL}/{FLAVOUR_TAG}/{im['patches']}"
    hid = f"flav-{p}-h"
    src = (f' &middot;\n    <a href="{FW_REPO}/blob/3.x/reimpl/profiles/{p}.toml">source: profiles/{p}.toml</a>'
           if PUBLIC_REPOS else "")
    return f'''<article class="flav" id="get-{p}" data-variant="{v}" aria-labelledby="{hid}">
  <div class="flav-head">
    <h{level} class="flav-name" id="{hid}"><span class="key" aria-hidden="true">{v}</span> {esc(im["name"])}</h{level}>
    {steps_svg(PATTERNS[p])}
  </div>
  <p class="flav-vibe">{esc(VIBE[p])}</p>
  <dl class="spec">
    <dt>Synths</dt><dd>{names(mods(im, "synth"))}</dd>
    <dt>Effects</dt><dd>{names(mods(im, "effect"))}</dd>
  </dl>
  {dl_button(url, f"Download the {esc(im['name'])} image", im["file"], sizes[im["file"]], variant=v)}
  <p class="flav-patch"><a href="{purl}">Patches: <span class="mono">{im["patches"]}</span></a> ({size_str(sizes[im["patches"]])})</p>
  <p class="fw-meta">{FLAVOUR_VERSION} &middot; {dates.get(im["file"], "")}{src}</p>
</article>'''


def stable_card(sizes):
    v = STABLE_VERSION

    def f(n):
        return f"{DL}/{STABLE_TAG}/{n}"
    files = [
        (f"OpenTracker-{v}-Patches.zip", "Patches", "82 patches"),
        (f"OpenTracker-{v}-Themes.zip", "Themes", "12 colour themes"),
        (f"OpenTracker-{v}-Projects.zip", "Test songs", "copy to /Projects"),
        (f"OpenTracker-{v}-Manual.pdf", "Manual (PDF)", "the 2.x user manual"),
    ]
    src = f' &middot;\n    <a href="{FW_REPO}/tree/2.x">source: branch 2.x</a>' if PUBLIC_REPOS else ""
    lis = "".join(f'<li><a href="{f(n)}">{label}</a> <span class="meta">{what}, {size_str(sizes[n])}</span></li>'
                  for n, label, what in files)
    return f'''<h2 id="stable-sec-h">OpenTracker {v}</h2>
<div class="stable">
  <div class="stable-text">
    <p>One image with all of the 2.x line: 16 tracks, five synth engines (ACD, FAT, VAP, WTFM, PERC),
    stereo samples, Mini-format projects, USB Storage mode, live resampling, streaming from the card and
    colour themes. <strong>Use this one for real work.</strong></p>
    <p class="fw-meta">{v} &middot; {STABLE_DATE}{src}</p>
  </div>
  <div class="stable-dl">
    {dl_button(f(STABLE_IMAGE), f"Download OpenTracker {v}", STABLE_IMAGE, sizes[STABLE_IMAGE], " dl-main")}
  </div>
</div>
<details class="fold">
  <summary>Patches, themes, test songs and the manual</summary>
  <div class="fold-body">
    <ul class="files">{lis}</ul>
    <p><a href="downloads.html#{STABLE_TAG}">All files, checksums and release notes</a> &middot;
    <a href="{CONTRIBUTE}">Source on GitHub: fork it and contribute</a></p>
  </div>
</details>'''


def stable_toc():
    return f'<li><a href="#{STABLE_TAG}">{STABLE_VERSION} stable</a></li>'


def stable_release(sums, images, notes_html):
    """The stable release section of downloads.html: head, intro, assets and notes."""
    t, v = STABLE_TAG, STABLE_VERSION
    prev = PREV_STABLE_TAG.lstrip("v")
    return f'''<section class="release" id="{t}" aria-labelledby="{t}-h">
      <div class="card-head"><h2 id="{t}-h">OpenTracker {v}</h2><span class="badge badge-stable">Stable</span><span class="tag">tag {t}</span></div>
      <p>The current stable release. Install <code>{STABLE_IMAGE}</code> as described on the
      <a href="2x.html#install">2.x page</a>. New in this release: {STABLE_NEWS}
      The previous release, {prev}, stays on its <a href="https://github.com/{ORG}/{SITE_REPO}/releases/tag/{PREV_STABLE_TAG}">release page</a>.</p>
      <p>The 2.x source is on GitHub: <a href="{CONTRIBUTE}">fork it and contribute</a>. Pull requests are welcome.</p>
{asset_table(t, sums, images)}
      <details class="fold notes">
        <summary>Release notes {v}</summary>
        <div class="fold-body notes-body">
{notes_html}
        </div>
      </details>
    </section>'''


def stable_packs(sizes):
    v = STABLE_VERSION
    pz, tz = f"OpenTracker-{v}-Patches.zip", f"OpenTracker-{v}-Themes.zip"
    return f'''<h3>For {v}</h3>
          <p><a href="{DL}/{STABLE_TAG}/{pz}">{pz}</a>:
          82 patches, ACD 12, FAT 8, VAP 16, WTFM 30 and PERC 16 kits (eight of them synthwave kits). Every
          patch has six named macros.</p>
          <h3>Themes for {v}</h3>
          <p><a href="{DL}/{STABLE_TAG}/{tz}">{tz}</a>:
          12 colour themes. Unzip to the root of the card, then pick one under Config &gt; General &gt; Display theme.</p>'''


def stable_manual(sizes):
    v = STABLE_VERSION
    m = f"OpenTracker-{v}-Manual.pdf"
    return f'''<p>The user manual for the 2.x line, for release {v}: 16 tracks, the synth slots and engines,
        stereo samples, USB Storage mode, live resampling, streaming from the card, themes, the Piano pad
        layout and more.</p>
        <div class="btn-row">
          <a class="btn primary" href="{DL}/{STABLE_TAG}/{m}">Download the manual (PDF, {size_str(sizes[m])})</a>
        </div>'''


def flavour_sections(images, sums, dates):
    out = []
    sha = {n: h for rows in sums.values() for n, h, _ in rows}
    size = {n: s for rows in sums.values() for n, _, s in rows}
    for p in FEATURED:
        im = next(i for i in images if i["profile"] == p)
        v, fn, pz = im["variant"], im["file"], im["patches"]
        feats = "".join(f'<li><strong>{esc(h)}</strong> {esc(d)}</li>' for h, d in FEATURES[p])
        shots = "".join(
            f'<figure class="shot"><a href="assets/shots/{f}" title="Open at full size (800 x 480)">'
            f'<img src="assets/shots/{f}" width="800" height="480" alt="{esc(c)}" loading="lazy"></a>'
            f'<figcaption>{esc(c)}</figcaption></figure>'
            for f, c in SHOTS.get(p, []))
        shots_div = (f'\n    <p class="meta">Screens from the OpenTracker simulator, running the same code as the firmware.</p>'
                     f'\n    <div class="shots">{shots}</div>') if shots else ""
        out.append(f'''<details class="flavour" id="get-{p}" data-variant="{v}">
  <summary>
    <span class="key" aria-hidden="true">{v}</span>
    <h3 class="flavour-name">{esc(im["name"])}</h3>
    <span class="flavour-vibe">{esc(VIBE[p])}</span>
    {steps_svg(PATTERNS[p])}
  </summary>
  <div class="flavour-body" id="inside-{p}">
    <p class="flavour-tag">{esc(TAGLINE[p])}</p>
    <div class="flavour-grid">
      <dl class="spec">
        <dt>Synths</dt><dd>{names(mods(im, "synth"))}</dd>
        <dt>Effects</dt><dd>{names(mods(im, "effect"))}</dd>
        <dt>File</dt><dd><a href="{DL}/{FLAVOUR_TAG}/{fn}" class="mono">{fn}</a> &middot; {size_str(size[fn])}</dd>
        <dt>Patches</dt><dd><a href="{DL}/{FLAVOUR_TAG}/{pz}" class="mono">{pz}</a> &middot; {size_str(size[pz])}</dd>
        <dt>SHA256</dt><dd class="sha">{sha[fn]}</dd>
        <dt>Build</dt><dd>{FLAVOUR_VERSION} &middot; {dates.get(fn, "")} &middot; <a href="downloads.html#{FLAVOUR_TAG}">all files</a></dd>
      </dl>
      <div class="flavour-get">
        {dl_button(f"{DL}/{FLAVOUR_TAG}/{fn}", f"Download {esc(im['name'])}", fn, size[fn], variant=v)}
        <ol class="mini-steps">
          <li>Back up your SD card.</li>
          <li>Copy <code>{fn}</code> to <code>/Firmware</code>. Keep the name.</li>
          <li>Copy <code>Patches</code> from <code>{pz}</code> to the root of the card and merge it.</li>
          <li><kbd>Config</kbd> &gt; <kbd>Firmware update</kbd>, select the image, confirm.</li>
        </ol>
      </div>
    </div>
    <h4>Inside {esc(im["name"])}</h4>
    <ul class="feats">{feats}</ul>{shots_div}
  </div>
</details>''')
    return "\n".join(out)


def md_inline(s):
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s


def md_to_html(text, shift=1):
    """A tiny Markdown subset: headings, paragraphs, - lists, 1. lists, **bold**, *italic*, `code`."""
    out, para, lst = [], [], None

    def flush_para():
        if para:
            out.append(f"<p>{md_inline(' '.join(para))}</p>")
            para.clear()

    def close_list():
        nonlocal lst
        if lst:
            out.append(f"</{lst}>")
            lst = None

    for line in text.splitlines():
        if not line.strip():
            flush_para()
            close_list()
            continue
        m = re.match(r"(#+)\s+(.*)", line)
        if m:
            flush_para(); close_list()
            lvl = min(len(m.group(1)) + shift, 6)
            out.append(f"<h{lvl}>{md_inline(m.group(2))}</h{lvl}>")
            continue
        m = re.match(r"(-|\d+\.)\s+(.*)", line)
        if m:
            flush_para()
            kind = "ul" if m.group(1) == "-" else "ol"
            if lst != kind:
                close_list()
                out.append(f"<{kind}>")
                lst = kind
            out.append(f"<li>{md_inline(m.group(2))}</li>")
            continue
        if lst and line.startswith("  "):
            out[-1] = out[-1][:-5] + " " + md_inline(line.strip()) + "</li>"
            continue
        close_list()
        para.append(line.strip())
    flush_para()
    close_list()
    return "\n".join(out)


LOGO = ('<svg class="logo" width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" focusable="false">'
        '<rect x="0" y="0" width="11" height="11" rx="2" class="l1"/><rect x="15" y="0" width="11" height="11" rx="2" class="l0"/>'
        '<rect x="0" y="15" width="11" height="11" rx="2" class="l0"/><rect x="15" y="15" width="11" height="11" rx="2" class="l1"/></svg>')


def header(page):
    items = [("2x.html", "2.x"), ("images.html", "Flavours"),
             ("modules.html", "Modules"), ("effects.html", "Effects"), ("downloads.html", "Downloads")]
    nav = "".join(
        f'<li><a href="{href}"{" aria-current=\"page\"" if href == page else ""}>{label}</a></li>'
        for href, label in items)
    return f'''<a class="skip" href="#main">Skip to content</a>
<header class="site-head">
  <div class="wrap head-in">
    <a class="brand" href="index.html" aria-label="OpenTracker home"{" aria-current=\"page\"" if page == "index.html" else ""}>{LOGO}<span>OpenTracker</span></a>
    <nav class="nav" aria-label="Main"><ul>{nav}</ul></nav>
  </div>
</header>'''


FOOTER_CODE = f'''
      <div>
        <h2>Code</h2>
        <ul>
          <li><a href="https://github.com/{ORG}/opentracker">opentracker</a>: the firmware</li>
          <li><a href="https://github.com/{ORG}/opentracker-synths">opentracker-synths</a>: synth modules</li>
          <li><a href="https://github.com/{ORG}/opentracker-fx">opentracker-fx</a>: effect modules</li>
        </ul>
      </div>''' if PUBLIC_REPOS else ""

FOOTER = f'''<footer class="site-foot">
  <div class="wrap">
    <div class="foot-grid">
      <div class="foot-brand">{LOGO}<span>OpenTracker</span></div>{FOOTER_CODE}
      <div>
        <h2>Help</h2>
        <ul>
          <li><a href="{ISSUES}">Report a bug or ask a question</a></li>
          <li><a href="index.html#install">How to install</a></li>
          <li><a href="{DL}/{PREVIEW_TAG}/OpenTracker-3.0.0-Manual.pdf">3.0 manual (PDF)</a></li>
          <li><a href="downloads.html">All releases and checksums</a></li>
        </ul>
      </div>
      <div>
        <h2>Site</h2>
        <ul>
          <li><a href="2x.html">2.x stable</a></li>
          <li><a href="images.html">3.0 flavours</a></li>
          <li><a href="modules.html">Modules: synths and effects</a></li>
          <li><a href="effects.html">Effects and sound examples</a></li>
          <li><a href="https://github.com/{ORG}/{SITE_REPO}">Site source</a></li>
        </ul>
      </div>
    </div>
    <p class="disclaimer">OpenTracker is a community project. It is not affiliated with, endorsed by or supported by
    Polyend. &ldquo;Polyend&rdquo; and &ldquo;Tracker&rdquo; are names of their owner, used here only to say which
    hardware this firmware runs on.</p>
  </div>
</footer>'''


def replace_block(text, name, content, fname):
    pat = re.compile(rf"(<!-- GEN:{re.escape(name)} -->)(.*?)(<!-- /GEN:{re.escape(name)} -->)", re.S)
    if not pat.search(text):
        sys.exit(f"{fname}: marker GEN:{name} missing")
    nl = "" if name in INLINE else "\n"
    return pat.sub(lambda m: m.group(1) + nl + content + nl + m.group(3), text)


# Blocks that sit inside a line of text, written without the surrounding newlines.
INLINE = {"stable-version"}


def sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sums(folder):
    """Verify a SHA256SUMS file in folder; exit on any mismatch."""
    with open(os.path.join(folder, "SHA256SUMS")) as f:
        for line in f:
            want, name = line.split(None, 1)
            name = name.strip().lstrip("*")
            if sha256(os.path.join(folder, name)) != want:
                sys.exit(f"{folder}/{name}: SHA256 does not match SHA256SUMS")


def stage_preview(releases, assets, tester_zip=None):
    """Copy the published 3.0 images and their patch zips into <assets>/<FLAVOUR_TAG>/,
    renaming Patches.zip to Patches-<flavour>-3.0.0.zip, and write a fresh SHA256SUMS."""
    import shutil
    import zipfile
    dest = os.path.join(assets, FLAVOUR_TAG)
    allowed = set()
    plan = []
    for variant, prof, _, _ in IMAGES:
        src = os.path.join(releases, f"3.0.0-{prof}")
        check_sums(src)
        ptf = f"PolyendTrackerOT{variant}300.ptf"
        allowed.add(ptf)
        plan += [(os.path.join(src, ptf), ptf),
                 (os.path.join(src, "Patches.zip"), f"Patches-{prof}-3.0.0.zip")]
    if tester_zip:
        with zipfile.ZipFile(tester_zip) as z:
            extra = {os.path.basename(n) for n in z.namelist() if n.endswith(".ptf")} - allowed
        if extra:
            sys.exit(f"{tester_zip} holds images that are not published: {', '.join(sorted(extra))}")
        plan.append((tester_zip, os.path.basename(tester_zip)))
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    for src, name in plan:
        shutil.copy2(src, os.path.join(dest, name))  # keeps the build date
    with open(os.path.join(dest, "SHA256SUMS"), "w") as f:
        for _, name in sorted(plan, key=lambda x: x[1]):
            f.write(f"{sha256(os.path.join(dest, name))}  {name}\n")
    check_sums(dest)
    print(f"staged {len(plan)} files in {dest}, SHA256SUMS checked")


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", required=True)
    ap.add_argument("--assets", required=True)
    ap.add_argument("--stage-from", metavar="RELEASES",
                    help="first re-stage the 3.0 preview assets from RELEASES/3.0.0-<flavour>/")
    ap.add_argument("--tester-zip", metavar="ZIP", help="with --stage-from: also attach this tester zip")
    a = ap.parse_args()
    if a.stage_from:
        stage_preview(a.stage_from, a.assets, a.tester_zip)

    images = load_profiles(a.profiles)
    used = {m for i in images for m in i["modules"]}
    data = {
        "previewTag": PREVIEW_TAG,
        "images": images,
        "modules": [dict(id=k, name=v["name"], kind=v["kind"]) for k, v in MODULES.items() if k in used],
    }
    with open(os.path.join(root, "assets", "data.js"), "w") as f:
        f.write("/* Generated by tools/build.py from the firmware's reimpl/profiles/*.toml. Do not edit. */\n")
        f.write("window.OT_DATA = " + json.dumps(data, indent=2) + ";\n")

    notes = {}
    tags = (STABLE_TAG, PREVIEW_TAG, PREV_PREVIEW_TAG) + OLDER_PREVIEW_TAGS + (FLAVOUR_TAG,)
    for tag in tags:
        with open(os.path.join(root, "notes", tag + ".md")) as f:
            notes[tag] = md_to_html(f.read(), shift=2)

    sums = {tag: read_sums(a.assets, tag) for tag in tags}
    oldest_first = (FLAVOUR_TAG,) + OLDER_PREVIEW_TAGS[::-1] + (PREV_PREVIEW_TAG, STABLE_TAG, PREVIEW_TAG)
    sizes = {n: s for tag in oldest_first for n, _, s in sums[tag]}   # newest wins
    by_p = {i["profile"]: i for i in images}
    dates = {}
    for tag in oldest_first:   # a newer release's file wins
        for n, _, _ in sums[tag]:
            st = os.stat(os.path.join(a.assets, tag, n))
            dates[n] = __import__("datetime").date.fromtimestamp(st.st_mtime).isoformat()
    blocks = {
        "hero-dl": hero_dl(sizes),
        "hero-art": hero_art(),
        "flavour-hero": "\n".join(hero_card(by_p[p]) for p in FEATURED),
        "flavour-sections": flavour_sections(images, sums, dates),
        "stable-card": stable_card(sizes),
        "image-cards": "\n".join(flavour_card(by_p[p], sizes, dates, level=3) for p in FEATURED),
        "image-rows": image_rows(images),
        "synth-cards": module_cards(images, "synth"),
        "effect-cards": module_cards(images, "effect"),
        f"assets-{STABLE_TAG}": asset_table(STABLE_TAG, sums[STABLE_TAG], images),
        f"assets-{PREVIEW_TAG}": asset_table(PREVIEW_TAG, sums[PREVIEW_TAG], images),
        f"notes-{STABLE_TAG}": notes[STABLE_TAG],
        f"notes-{PREVIEW_TAG}": notes[PREVIEW_TAG],
        f"assets-{PREV_PREVIEW_TAG}": asset_table(PREV_PREVIEW_TAG, sums[PREV_PREVIEW_TAG], images),
        f"notes-{PREV_PREVIEW_TAG}": notes[PREV_PREVIEW_TAG],
        **{f"assets-{t}": asset_table(t, sums[t], images) for t in OLDER_PREVIEW_TAGS},
        **{f"notes-{t}": notes[t] for t in OLDER_PREVIEW_TAGS},
        f"assets-{FLAVOUR_TAG}": asset_table(FLAVOUR_TAG, sums[FLAVOUR_TAG], images),
        f"notes-{FLAVOUR_TAG}": notes[FLAVOUR_TAG],
        "notes-stable": notes[STABLE_TAG],
        "stable-version": STABLE_VERSION,
        "stable-toc": stable_toc(),
        "stable-release": stable_release(sums[STABLE_TAG], images, notes[STABLE_TAG]),
        "stable-packs": stable_packs(sizes),
        "stable-manual": stable_manual(sizes),
        "footer": FOOTER,
    }
    for page in ("index.html", "2x.html", "images.html", "modules.html", "effects.html", "downloads.html", "404.html"):
        p = os.path.join(root, page)
        with open(p) as f:
            text = f.read()
        text = replace_block(text, "header", header(page), page)
        for name, content in blocks.items():
            if f"<!-- GEN:{name} -->" in text:
                text = replace_block(text, name, content, page)
        # A marker no block fills (say, notes for an older tag) would keep stale text.
        stale = set(re.findall(r"<!-- GEN:([\w.-]+) -->", text)) - set(blocks) - {"header"}
        if stale:
            sys.exit(f"{page}: no block for marker(s) {', '.join(sorted(stale))}")
        with open(p, "w") as f:
            f.write(text)
    print("ok:", ", ".join(i["name"] for i in images))


if __name__ == "__main__":
    main()
