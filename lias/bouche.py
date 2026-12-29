"""Fabrique la voix de LiaS, dans un programme à part. Une demande JSON par ligne, puis le son : taux et taille sur 4 octets, valeurs sur 16 bits."""
import json, struct, sys

import numpy as np
from piper_tts import PiperVoice, SynthesisConfig

voix, sortie = {}, sys.stdout.buffer
for l in sys.stdin.buffer:
    try:
        d = json.loads(l)
        v = voix.get(d["fichier"]) or voix.setdefault(d["fichier"], PiperVoice.load(d["fichier"]))
        bouts = [np.clip(a.audio_float_array, -1, 1) for a in v.synthesize(d["texte"], SynthesisConfig(speaker_id=d.get("locuteur")))]
        son = (np.concatenate(bouts) * 32000).astype("<i2").tobytes() if bouts else b""
        sortie.write(struct.pack("<II", v.config.sample_rate, len(son)) + son)
    except Exception:
        sortie.write(struct.pack("<II", 0, 0))
    sortie.flush()
