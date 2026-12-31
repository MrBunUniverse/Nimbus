"""Runs on the Colab machine after Blender: makes the frames that were not rendered, from the ones either side.

Reads out/tmp/pairs.json and keep/, writes NNNNN.png into out/. A frame it does not write is rendered by Blender afterwards.

The network is Practical-RIFE 4.25 (https://github.com/hzwer/Practical-RIFE), as packaged in vs-rife
(https://github.com/HolyWu/vs-rife). MIT License, Copyright (c) 2021 hzwer. Permission is hereby granted, free of charge,
to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense,
and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following
conditions: The above copyright notice and this permission notice shall be included in all copies or substantial portions of
the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO
THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE,
ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE."""
import hashlib, json, os, signal, urllib.request

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
WEIGHTS = os.path.join(ROOT, "flownet.pkl")
URL = "https://github.com/HolyWu/vs-rife/releases/download/model/flownet_v4.25.pkl"
SHA256 = "6615790efd627772917205db291f51cd392528a157ecbb2ecaeec3bff8eb6de2"
# mean pixel change between neighbours (0 to 1) above which a frame is rendered, not made. Measured on two real renders:
# the smeared frames were mostly above it, the good ones below. A lower value renders more.
TOO_DIFFERENT = .045
STUCK = 300             # seconds without finishing a step before this gives up and Blender renders the rest


def conv(i, o, stride):
    return nn.Sequential(nn.Conv2d(i, o, 3, stride, 1), nn.LeakyReLU(.2, True))


class Head(nn.Module):
    def __init__(self):
        super().__init__()
        self.cnn0 = nn.Conv2d(3, 16, 3, 2, 1); self.cnn1 = nn.Conv2d(16, 16, 3, 1, 1); self.cnn2 = nn.Conv2d(16, 16, 3, 1, 1)
        self.cnn3 = nn.ConvTranspose2d(16, 4, 4, 2, 1); self.relu = nn.LeakyReLU(.2, True)

    def forward(self, x):
        x = self.relu(self.cnn0(x))
        x = self.relu(self.cnn1(x))
        return self.cnn3(self.relu(self.cnn2(x)))


class ResConv(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.conv = nn.Conv2d(c, c, 3, 1, 1); self.beta = nn.Parameter(torch.ones((1, c, 1, 1))); self.relu = nn.LeakyReLU(.2, True)

    def forward(self, x): return self.relu(self.conv(x) * self.beta + x)


class IFBlock(nn.Module):
    def __init__(self, i, c):
        super().__init__()
        self.conv0 = nn.Sequential(conv(i, c // 2, 2), conv(c // 2, c, 2))
        self.convblock = nn.Sequential(*(ResConv(c) for _ in range(8)))
        self.lastconv = nn.Sequential(nn.ConvTranspose2d(c, 4 * 13, 4, 2, 1), nn.PixelShuffle(2))

    def forward(self, x, flow, scale):
        x = F.interpolate(x, scale_factor=1 / scale, mode="bilinear")
        if flow is not None: x = torch.cat((x, F.interpolate(flow, scale_factor=1 / scale, mode="bilinear") / scale), 1)
        tmp = F.interpolate(self.lastconv(self.convblock(self.conv0(x))), scale_factor=scale, mode="bilinear")
        return tmp[:, :4] * scale, tmp[:, 4:5], tmp[:, 5:]


def warp(image, flow):
    """Pull `image` along `flow`, which is in pixels."""
    h, w = image.shape[2:]
    y, x = torch.meshgrid(torch.linspace(-1, 1, h, device=image.device), torch.linspace(-1, 1, w, device=image.device), indexing="ij")
    grid = torch.stack((x + flow[:, 0] * 2 / (w - 1), y + flow[:, 1] * 2 / (h - 1)), -1)
    return F.grid_sample(image, grid, mode="bilinear", padding_mode="border", align_corners=True)


class IFNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.block0 = IFBlock(15, 192)
        self.block1 = IFBlock(28, 128); self.block2 = IFBlock(28, 96); self.block3 = IFBlock(28, 64); self.block4 = IFBlock(28, 32)
        self.encode = Head()

    def forward(self, a, b):
        """The picture half way between a and b."""
        f0, f1 = self.encode(a), self.encode(b)
        t = torch.full_like(a[:, :1], .5)
        flow, mask, feat = self.block0(torch.cat((a, b, f0, f1, t), 1), None, 16)
        for block, scale in ((self.block1, 8), (self.block2, 4), (self.block3, 2), (self.block4, 1)):
            x = torch.cat((warp(a, flow[:, :2]), warp(b, flow[:, 2:]), warp(f0, flow[:, :2]), warp(f1, flow[:, 2:]), t, mask, feat), 1)
            more, mask, feat = block(x, flow, scale)
            flow = flow + more
        mask = torch.sigmoid(mask)
        return warp(a, flow[:, :2]) * mask + warp(b, flow[:, 2:]) * (1 - mask)


def weights():
    def right():
        if not os.path.isfile(WEIGHTS): return False
        with open(WEIGHTS, "rb") as f: return hashlib.sha256(f.read()).hexdigest() == SHA256
    if not right():
        urllib.request.urlretrieve(URL, WEIGHTS)
        if not right(): raise SystemExit("Error: The in-between model download did not match its checksum.")
    return WEIGHTS


def load(device):
    net = IFNet()
    saved = torch.load(weights(), map_location="cpu", weights_only=True)
    saved = {k.removeprefix("module."): v for k, v in saved.items()}
    ours = net.state_dict()
    missing = ours.keys() - saved.keys()        # the file also holds parts used only in training
    if missing: raise SystemExit(f"Error: The in-between model does not fit: {sorted(missing)[0]}")
    net.load_state_dict({k: saved[k] for k in ours})
    return net.eval().to(device)


def picture(path, device):
    """A PNG as 1×3×H×W in 0..1, or None when it is not there or has more than plain 8-bit colour."""
    try:
        with Image.open(path) as image:
            if image.mode != "RGB": return None
            return torch.from_numpy(np.array(image)).to(device).permute(2, 0, 1)[None].float() / 255
    except FileNotFoundError: return None


@torch.inference_mode()
def between(net, a, b):
    h, w = a.shape[2:]
    pad = (0, -w % 128, 0, -h % 128)
    out = net(F.pad(a, pad), F.pad(b, pad))[:, :, :h, :w]
    return (out[0].clamp(0, 1) * 255).round().byte().permute(1, 2, 0).cpu().numpy()


def run(root=ROOT):
    out, keep = os.path.join(root, "out"), os.path.join(root, "keep")
    tmp = os.path.join(out, "tmp")
    try:
        with open(os.path.join(tmp, "pairs.json")) as f: pairs = json.load(f)
    except FileNotFoundError: return
    if not pairs: return
    try: os.remove(os.path.join(tmp, "progress.json"))      # Blender's last frame is no longer what is happening
    except FileNotFoundError: pass
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu" and "COLAB_RELEASE_TAG" in os.environ: raise SystemExit("Error: No GPU for the in-between frames.")
    signal.alarm(STUCK)         # ends the process, even inside a stalled download or a hung GPU call: the GPU is billed
    net = load(device)
    made, refused = [], 0
    for n in pairs:
        signal.alarm(STUCK)
        a, b = (picture(os.path.join(keep, f"{m:05d}.png"), device) for m in (n - 1, n + 1))
        if a is None or b is None or a.shape != b.shape or (a - b).abs().mean() > TOO_DIFFERENT: refused += 1; continue
        part = os.path.join(tmp, "between.png")
        Image.fromarray(between(net, a, b)).save(part)
        made.append(n)                                  # listed before it is published, so it is never taken for a render
        with open(os.path.join(tmp, "made.part"), "w") as f: json.dump(made, f)
        os.replace(os.path.join(tmp, "made.part"), os.path.join(tmp, "made.json"))
        os.replace(part, os.path.join(out, f"{n:05d}.png"))
    signal.alarm(0)
    if refused: print("Error: The picture changes too fast there to make them.")


if __name__ == "__main__": run()
