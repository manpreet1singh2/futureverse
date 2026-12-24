"""Runs inside the separate voice environment, not in the main program.
Speaks every line of a job file with Chatterbox Multilingual (MIT licence) on the processor and writes one WAV file per line.
It holds no keys or passwords and uses the network only for the first download of the openly licensed model."""
import json, sys, time


def main(path):
    job = json.load(open(path, encoding="utf-8"))
    import soundfile as sf, torch
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    torch.set_num_threads(job.get("threads", 4))
    t0 = time.time()
    model = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    builtin, voices, made = model.conds, {}, {}
    print(f"Voice model ready in {time.time() - t0:.0f} s", flush=True)
    for n, line in enumerate(job["lines"]):
        t = time.time()
        try:
            ref = line.get("ref")
            if ref and ref not in voices:
                model.prepare_conditionals(ref, exaggeration=line["exaggeration"])
                voices[ref] = model.conds
            model.conds = voices[ref] if ref else builtin
            torch.manual_seed(job.get("seed", 0) + n + 1000 * job.get("attempt", 0))
            wav = model.generate(line["text"], language_id=line["language"], exaggeration=line["exaggeration"], cfg_weight=line["cfg"], temperature=line["temperature"])
            audio = wav.squeeze(0).numpy()
            sf.write(line["out"], audio, model.sr)
            made[line["out"]] = {"made_in": round(time.time() - t, 1), "length": round(len(audio) / model.sr, 2)}
            print(f"Line {n + 1}/{len(job['lines'])}: {made[line['out']]['length']} s of speech made in {made[line['out']]['made_in']} s", flush=True)
        except Exception as err:
            print(f"Line {n + 1} failed: {err}"[:300], flush=True)
    json.dump({"lines": made, "total": round(time.time() - t0, 1)}, open(job["report"], "w"))


if __name__ == "__main__":
    main(sys.argv[1])
