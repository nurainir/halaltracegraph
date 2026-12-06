"""Build SRT + overlays + final MP4 from raw/*.webm"""
import glob, subprocess, textwrap, os
from PIL import Image, ImageDraw, ImageFont

D = "/home/claude/video"
CW, CH, SCREEN_H, BAND = 1920, 1080, 960, 120
DEV, URL = "Nur Aini Rakhmawati", "https://nurainir.github.io/halaltracegraph/"
FONT = "/usr/share/fonts/opentype/inter/Inter-{}.otf"
f = lambda w, s: ImageFont.truetype(FONT.format(w), s)

# ---- cues per scene window (start, end, [phrases]) ----
SCENES = [
 (0, 14, ["Halal status isn't a label.", "It's a chain: product, ingredient, supplier, certificate.",
          "HalalTrace Graph puts fifty products in a graph,", "running entirely in your browser on Relate's WebAssembly build."]),
 (14, 30, ["Take this chocolate wafer.", "The emulsifier E471 has no known origin,",
           "so the verdict is doubtful, and the reason is spelled out.", "Hover any node and its whole path lights up."]),
 (30, 42, ["Labels are messy.", "Type package wording, in English or Indonesian,", "and vector search matches it to E471."]),
 (42, 62, ["Now meat.", "Chicken must come from a certified poultry slaughterhouse,", "beef from a certified abattoir.",
           "These nuggets trace to Mitra Poultry Slaughterhouse,", "and the flour, salt and seasoning suppliers are certified too."]),
 (62, 84, ["What if that slaughterhouse's certificate is revoked?", "One click.", "The graph finds every affected product",
           "and the verdict agent re-judges them.", "Three chicken products flip from halal to doubtful."]),
 (84, 104, ["Every verdict is auditable.", "The old halal verdict and the new doubtful one are both kept,",
            "each linked to the tool call that produced its evidence,", "the agent that ran it, and the nodes it touched."]),
 (104, 114, ["Failures are recorded too:", "rolled back, logged, with a hint an agent can act on."]),
 (114, 120, ["HalalTrace Graph.", "Connected context you can trace.", "Built on Relate."]),
]

def cues():
    out = []
    for a, b, phrases in SCENES:
        rate, gap, lead = 15.0, 0.25, 0.5
        durs = [max(len(p) / rate, 1.3) for p in phrases]
        total = sum(durs) + gap * (len(phrases) - 1)
        avail = (b - a) - lead - 0.3
        k = min(1.0, avail / total)
        t = a + lead
        for p, d in zip(phrases, durs):
            out.append((t, t + d * k, p)); t += d * k + gap * k
    return out

def ts(t):
    h, m = int(t // 3600), int(t % 3600 // 60); s = t % 60
    return f"{h:02d}:{m:02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}".replace(",1000", ",999")

def write_srt(path):
    with open(path, "w", encoding="utf-8") as fh:
        for i, (a, b, text) in enumerate(cues(), 1):
            fh.write(f"{i}\n{ts(a)} --> {ts(b)}\n{chr(10).join(textwrap.wrap(text, 64))}\n\n")

def ass_ts(t):
    h, m = int(t // 3600), int(t % 3600 // 60); sec = t % 60
    return f"{h}:{m:02d}:{sec:05.2f}"

def write_ass(path):
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
            "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            "Style: Cap,Inter,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,2,60,60,52,1\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(head)
        for a, b, text in cues():
            fh.write(f"Dialogue: 0,{ass_ts(a)},{ass_ts(b)},Cap,,0,0,0,,{text}\n")

def rr(d, box, r, fill):
    d.rounded_rectangle(box, r, fill=fill)

def make_overlays():
    # footer band (always): developer + live demo, under the caption zone
    footer = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); d = ImageDraw.Draw(footer)
    d.rectangle((0, SCREEN_H, CW, CH), fill=(15, 21, 20, 255))
    txt = f"Developer: {DEV}   ·   Live demo: {URL}"
    ft = f("Regular", 21); w = d.textlength(txt, font=ft)
    d.text(((CW - w) / 2, CH - 36), txt, font=ft, fill=(154, 166, 157, 255))
    footer.save(f"{D}/ov_footer.png")
    # lower-third (intro)
    lt = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); d = ImageDraw.Draw(lt)
    rr(d, (40, 740, 760, 920), 16, (15, 21, 20, 235))
    d.rectangle((40, 740, 50, 920), fill=(76, 194, 166, 255))
    d.text((78, 762), "HalalTrace Graph", font=f("Bold", 46), fill=(255, 255, 255, 255))
    d.text((78, 826), f"Developer: {DEV}", font=f("SemiBold", 28), fill=(232, 236, 232, 255))
    d.text((78, 868), "Built on Relate by Neo4j · synthetic data", font=f("Regular", 22), fill=(154, 166, 157, 255))
    lt.save(f"{D}/ov_lower.png")
    # end card
    ec = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); d = ImageDraw.Draw(ec)
    d.rectangle((0, 0, CW, CH), fill=(11, 16, 15, 235))
    logo = Image.open("/home/claude/halaltrace/web/assets/its-logo.png").convert("RGB")
    lg = logo.resize((190, 190), Image.LANCZOS)
    rr(d, (CW // 2 - 108, 150, CW // 2 + 108, 366), 24, (255, 255, 255, 255)); ec.paste(lg, (CW // 2 - 95, 163))
    def center(y, t, font, fill):
        w = d.textlength(t, font=font); d.text(((CW - w) / 2, y), t, font=font, fill=fill)
    center(410, "HalalTrace Graph", f("Bold", 74), (255, 255, 255, 255))
    center(512, "Trace halal status from product to supplier, with an audit trail", f("Regular", 32), (190, 200, 193, 255))
    center(612, f"Developer: {DEV}", f("SemiBold", 42), (76, 194, 166, 255))
    center(700, "Live demo", f("Regular", 26), (154, 166, 157, 255))
    center(742, URL, f("SemiBold", 40), (255, 255, 255, 255))
    center(850, "Synthetic data · audit support, not a halal determination", f("Regular", 24), (154, 166, 157, 255))
    ec.save(f"{D}/ov_end.png")

def render(offset):
    raw = sorted(glob.glob(f"{D}/raw/*.webm"))[-1]
    style = ("FontName=Inter,FontSize=30,Bold=1,Alignment=2,MarginV=48,BorderStyle=1,Outline=0,Shadow=0,"
             "PrimaryColour=&H00FFFFFF&")
    fc = (f"[0:v]fps=30,scale={CW}:{SCREEN_H}:flags=lanczos,pad={CW}:{CH}:0:0:color=0x0f1514[b];"
          f"[b][1:v]overlay=0:0[v1];"
          f"[v1][2:v]overlay=0:0:enable='between(t,0.8,8)'[v2];"
          f"[v2][3:v]overlay=0:0:enable='between(t,114.2,120)'[v3];"
          f"[v3]ass={D}/captions.ass[v]")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{offset:.3f}", "-t", "120", "-i", raw,
           "-loop", "1", "-i", f"{D}/ov_footer.png", "-loop", "1", "-i", f"{D}/ov_lower.png", "-loop", "1", "-i", f"{D}/ov_end.png",
           "-filter_complex", fc, "-map", "[v]", "-t", "120", "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart", f"{D}/HalalTrace-Graph-demo.mp4"]
    subprocess.run(cmd, check=True)

if __name__ == "__main__":
    write_srt(f"{D}/captions.srt"); write_ass(f"{D}/captions.ass"); make_overlays()
    off = float(open(f"{D}/raw/offset.txt").read())
    render(off)
    print("done")
