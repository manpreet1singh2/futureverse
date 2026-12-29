"""Runs inside the separate voice environment, not in the main program.
Speaks every line of a job file with VoxCPM2 (OpenBMB, Apache-2.0 licence, 30 languages incl. Hindi) on the processor and writes one WAV file per line.
Each character gets a voice made from a short written description once, kept on disk, and every later line copies that voice, so a character never changes voice inside a film.
It holds no keys or passwords and uses the network only for the first download of the openly licensed model."""
import json, os, sys, time


def main(path):
    job = json.load(open(path, encoding="utf-8"))
    import soundfile as sf, torch
    from voxcpm import VoxCPM
    torch.set_num_threads(job.get("threads", 4))
    t0 = time.time()
    model = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
    rate, refs, made = model.tts_model.sample_rate, {}, {}
    print(f"Voice model ready in {time.time() - t0:.0f} s", flush=True)
    attempt = job.get("attempt", 0)
    for n, line in enumerate(job["lines"]):
        t = time.time()
        try:
            ref = line["ref_file"]
            if ref not in refs:
                if not os.path.exists(ref):         # the character's voice is made once and kept, also for a second try
                    torch.manual_seed(line.get("voice_seed") or job.get("seed", 0) + line["speaker_no"])
                    sf.write(ref, model.generate(text=f"({line['design']}){line['sample']}", cfg_value=2.0, inference_timesteps=10), rate)
                refs[ref] = ref
            torch.manual_seed(job.get("seed", 0) + n + 1000 * attempt)
            wav = model.generate(text=f"({line['design']}{line.get('mood', '')}){line['text']}", reference_wav_path=ref, cfg_value=2.0 + .4 * attempt, inference_timesteps=10)
            sf.write(line["out"], wav, rate)
            made[line["out"]] = {"made_in": round(time.time() - t, 1), "length": round(len(wav) / rate, 2)}
            print(f"Line {n + 1}/{len(job['lines'])}: {made[line['out']]['length']} s of speech made in {made[line['out']]['made_in']} s", flush=True)
        except Exception as err:
            print(f"Line {n + 1} failed: {err}"[:300], flush=True)
    json.dump({"lines": made, "total": round(time.time() - t0, 1)}, open(job["report"], "w"))


if __name__ == "__main__":
    main(sys.argv[1])
