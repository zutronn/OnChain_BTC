"""House presenter: lip-sync the AI-generated portrait presenter.png to a voice file, then face-restore.
usage: presenter_photo.py voice.wav out_dir fps
Wav2Lip GAN 96 (ONNX) for the mouth, GFPGAN 1.4 (ONNX) on every other frame (mouth at fps/2, duplicated) to keep CPU time ~1 s per output frame.
Models download once to ~/.cache/ocz-reel. The portrait is a non-existent person made with SD-Turbo (seed 21); label posts as AI where a platform asks.
"""
import os, sys, urllib.request, numpy as np, cv2, librosa, onnxruntime as ort
from scipy import signal
HERE = os.path.dirname(os.path.abspath(__file__)); CACHE = os.path.expanduser("~/.cache/ocz-reel"); os.makedirs(CACHE, exist_ok=True)
BOX = (180, 190, 368, 420)                                               # face box in presenter.png (x0,y0,x1,y1)
LM = np.float32([[228, 242], [316, 242], [272, 296], [237, 341], [306, 341]])   # eyes, nose, mouth corners
TPL = np.float32([[0.37691676, 0.46864664], [0.62285697, 0.46912813], [0.50123859, 0.61331904], [0.39308822, 0.72541100], [0.61150205, 0.72490465]]) * 512
def model(name):
    p = os.path.join(CACHE, name)
    if not os.path.exists(p): urllib.request.urlretrieve(f"https://huggingface.co/facefusion/models-3.0.0/resolve/main/{name}", p)
    return p
def main(wav_p, out, fps):
    os.makedirs(out, exist_ok=True)
    so = ort.SessionOptions(); so.intra_op_num_threads = os.cpu_count() or 2
    w2l = ort.InferenceSession(model("wav2lip_gan_96.onnx"), so, providers=["CPUExecutionProvider"])
    gfp = ort.InferenceSession(model("gfpgan_1.4.onnx"), so, providers=["CPUExecutionProvider"]); gin = gfp.get_inputs()[0].name
    wav, _ = librosa.load(wav_p, sr=16000)
    y = signal.lfilter([1, -0.97], [1], wav)
    D = librosa.stft(y=y, n_fft=800, hop_length=200, win_length=800)
    S = 20 * np.log10(np.maximum(1e-5, librosa.filters.mel(sr=16000, n_fft=800, n_mels=80, fmin=55, fmax=7600) @ np.abs(D))) - 20
    M = np.clip(8 * ((S + 100) / 100) - 4, -4, 4).astype(np.float32)
    n = int(len(wav) / 16000 * fps)
    base = cv2.imread(os.path.join(HERE, "presenter.png")); x0, y0, x1, y1 = BOX; h, w = y1 - y0, x1 - x0
    face = base[y0:y1, x0:x1]; ref = cv2.resize(face, (96, 96), interpolation=cv2.INTER_AREA)
    masked = ref.copy(); masked[48:] = 0
    target = np.concatenate([masked, ref], axis=2).transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    pm = np.zeros((h, w), np.float32); cv2.ellipse(pm, (w // 2, int(h * 0.74)), (int(w * 0.36), int(h * 0.27)), 0, 0, 360, 1, -1)
    pm = cv2.GaussianBlur(pm, (0, 0), w * 0.06)[..., None]
    A, _ = cv2.estimateAffinePartial2D(LM, TPL, method=cv2.LMEDS); inv = cv2.invertAffineTransform(A)
    m512 = np.zeros((512, 512), np.float32); cv2.rectangle(m512, (40, 40), (472, 472), 1, -1); m512 = cv2.GaussianBlur(m512, (0, 0), 24)
    mback = cv2.warpAffine(m512, inv, (base.shape[1], base.shape[0]))[..., None]
    last = None
    for i in range(n):
        dst = f"{out}/{i:05d}.jpg"
        if i % 2 == 1 and last is not None:
            cv2.imwrite(dst, last, [cv2.IMWRITE_JPEG_QUALITY, 95]); continue
        s = int(i * 80 / fps); ch = M[:, s:s + 16]
        if ch.shape[1] < 16: ch = np.pad(ch, ((0, 0), (0, 16 - ch.shape[1])), mode="edge")
        o = w2l.run(None, {"source": ch[None, None], "target": target})[0][0]
        o = cv2.resize((np.clip(o.transpose(1, 2, 0), 0, 1) * 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
        fr = base.copy(); fr[y0:y1, x0:x1] = (o * pm + face * (1 - pm)).astype(np.uint8)
        crop = cv2.warpAffine(fr, A, (512, 512), borderMode=cv2.BORDER_REPLICATE)
        x = ((crop[:, :, ::-1].astype(np.float32) / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)[None]
        r = ((np.clip(gfp.run(None, {gin: x})[0][0], -1, 1) + 1) / 2 * 255).transpose(1, 2, 0)[:, :, ::-1]
        r = (r * 0.8 + crop * 0.2).astype(np.uint8)
        fr = (cv2.warpAffine(r, inv, (base.shape[1], base.shape[0])) * mback + fr * (1 - mback)).astype(np.uint8)
        cv2.imwrite(dst, fr, [cv2.IMWRITE_JPEG_QUALITY, 95]); last = fr
    print(n)
if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]))
