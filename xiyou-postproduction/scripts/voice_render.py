#!/usr/bin/env python3
"""用已确认的合成声线生成单句干声。依赖本地 MLX Audio、NumPy、FFmpeg。"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

LIB = Path(__file__).resolve().parents[1] / 'assets' / '声线库' / '已确认.json'
CACHE = Path.home() / 'Library/Caches/XiyouVoice/Qwen3-TTS-12Hz-1.7B-CustomVoice-4bit-f35faf19b0'


def speaker_mix(model, spec, speaker, mx):
    """复现试演脚本的说话人嵌入与范数加权，单声源原样使用。"""
    ids = model.config.talker_config.spk_id
    names, weights = [], []
    for part in (spec or speaker).split('+'):
        name, _, weight = part.strip().partition('*')
        name = name.lower().strip()
        w = float(weight or 1)
        if name not in ids or not math.isfinite(w) or w < 0:
            raise ValueError(f'声线配置无法使用 {part}')
        names.append(name)
        weights.append(w)
    if names[0] != speaker.lower() or weights[0] <= 0:
        raise ValueError('混合主声源与选角记录不一致')
    if len(names) == 1:
        return
    emb = model.talker.get_input_embeddings()
    ref = [emb(mx.array([[ids[n]]])) for n in names]
    h = sum(w * x for w, x in zip(weights, ref))
    h = h * sum(w * mx.linalg.norm(x) for w, x in zip(weights, ref)) / mx.linalg.norm(h)

    def wrapped(x):
        if x.shape == (1, 1) and x.item() == ids[names[0]]:
            return h.astype(ref[0].dtype)
        return emb(x)
    object.__setattr__(model.talker, 'get_input_embeddings', lambda: wrapped)


def anchored(args,role):
    import numpy as np
    import mlx.core as mx
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    from mlx_audio.tts.utils import load_model
    ref=role['reference']
    src=args.config.resolve().parent/ref['path']
    if not src.exists() and (LIB.parent/ref['path']).exists():
        src=LIB.parent/ref['path']
    if hashlib.sha256(src.read_bytes()).hexdigest()!=ref['sha256']:
        raise ValueError('参考录音校验失败，请恢复已选版本。')
    target=(args.model if args.model!=CACHE else CACHE.parent/role['model']).resolve()
    cfg=json.loads((target/'config.json').read_text())
    if cfg['tts_model_type']!='base' or cfg['quantization']['bits']!=4 or cfg['tts_model_size']!='1b7':
        raise ValueError('复试02 使用本机 Qwen3-TTS-1.7B Base 4bit。')
    phrase=args.text.strip().replace('……','，').lstrip('，')
    if not phrase:raise ValueError('缺少台词')
    out=args.out.expanduser().absolute()
    sidecar=out.with_suffix('.json')
    if out.suffix.lower()!='.wav' or out.exists() or sidecar.exists():raise ValueError('需指定新的 WAV 输出文件。')
    params=role['settings']
    seed=params['seed'] if args.take is None else args.take
    # Base follows the reference and text punctuation. The acting note is kept for review only.
    opt=dict(text=phrase,ref_audio=str(src),ref_text=ref['text'],lang_code='chinese',temperature=params['temperature'],
        repetition_penalty=params['repetition_penalty'],top_p=params['top_p'],top_k=params['top_k'],max_tokens=max(96,len(phrase)*9),verbose=False)
    m=load_model(str(target))
    mx.random.seed(seed)
    arr=np.concatenate([np.asarray(z.audio,dtype=np.float32).flatten() for z in m.generate(**opt)])
    if not np.isfinite(arr).all() or np.max(np.abs(arr))<0.001:raise ValueError('干声不可用')
    pitch=role.get('pitch',0)
    factor=2**(pitch/12)
    fil=f'asetrate={round(24000*factor)},aresample=24000,atempo={1/factor}' if pitch else 'anull'
    pcm=(np.clip(np.pad(arr,(480,1950)),-.999,.999)*32767).astype('<i2').tobytes()
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        f=Path(tmp)/'line.wav'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','s16le','-ar','24000','-ac','1','-i','pipe:0','-af',fil,'-c:a','pcm_s16le',str(f)],input=pcm,check=True)
        meta=dict(role=args.role,model=target.name,voice_id=role['id'],reference_sha256=ref['sha256'],pitch=pitch,seed=seed,
                  direction_for_review=args.emotion,original_text=args.text,params=opt,sha256=hashlib.sha256(f.read_bytes()).hexdigest())
        met=Path(tmp)/'line.json'
        met.write_text(json.dumps(meta,ensure_ascii=False,indent=2))
        f.replace(out)
        met.replace(sidecar)
    print(args.role,role['id'],out)


def voice_name(name,config):
    """只匹配登记中的确切称呼。旧集化名、同姓和近似名称不推断声线。"""
    name=name.strip()
    if name in config['roles']:
        return name
    registry=LIB.parent.parent/'角色库'/'登记.json'
    if registry.is_file():
        matches={a['role'] for a in json.loads(registry.read_text(encoding='utf-8-sig'))['entries']
                 if name in a['alias'] or name==a['id']}
        if len(matches)>1:
            raise ValueError('别名不唯一，请使用档案中的正式角色名')
        if matches:
            return matches.pop()
    return name


def render(args):
    config = json.loads(args.config.read_text(encoding='utf-8-sig'))
    args.role=voice_name(args.role,config)
    role = config['roles'].get(args.role)
    if not role or role.get('confirmed') is not True:
        raise ValueError(f'角色「{args.role}」尚未确认声线')
    for sample in role.get('samples', []):
        fp=args.config.resolve().parent/sample['path']
        if not fp.is_file(): fp=LIB.parent/sample['path']
        if hashlib.sha256(fp.read_bytes()).hexdigest()!=sample['sha256']:
            raise ValueError('已选试音不匹配，请恢复选声档案')
    if args.model!=CACHE and args.model.name!=role['model']:
        raise ValueError('指定模型与确认档不一致，不能替换已选声线')
    settings = role['settings']
    if role.get('reference'):
        return anchored(args,role)
    seed, speaker = int(settings['seed']), settings['speaker']
    mix = role.get('mix') or speaker
    pitch = float(role['pitch'])
    phrase = args.text.strip().replace('……', '，').lstrip('，')
    style = (role.get('style') or settings.get('instruct') or '').strip()
    if not phrase or not style or not speaker or not math.isfinite(pitch):
        raise ValueError('请检查台词、角色提示词、说话人和半音数')
    out = args.out.expanduser().absolute()
    sidecar = out.with_suffix('.json')
    if out.suffix.lower() != '.wav' or sidecar.resolve() == args.config.resolve():
        raise ValueError('请指定独立的 .wav 输出文件')
    if out.exists() or sidecar.exists():
        raise ValueError('输出 WAV 或同名 JSON 已存在，请使用新文件名')
    if not shutil.which('ffmpeg'):
        raise ValueError('未找到 FFmpeg')
    path = (args.model if args.model!=CACHE else CACHE.parent/role['model']).expanduser().resolve()
    cfg = json.loads((path / 'config.json').read_text())
    if (cfg.get('model_type'), cfg.get('tts_model_size'), cfg.get('tts_model_type'),
        cfg.get('quantization', {}).get('bits')) != ('qwen3_tts', '1b7', 'custom_voice', 4):
        raise ValueError('需要本地 Qwen3-TTS-12Hz-1.7B-CustomVoice-4bit 权重')
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    import numpy as np
    import mlx.core as mx
    from mlx_audio.tts.utils import load_model

    options = {k: settings[k] for k in ('speaker', 'language', 'temperature', 'top_k',
                                        'top_p', 'repetition_penalty', 'max_tokens')}
    # 试演短句的上限可能截断长台词。仅在台词变长时放宽解码上限。
    if len(phrase) > len(settings.get('text', '')):
        options['max_tokens'] = max(options['max_tokens'], 32 + 6 * len(phrase))
    options.update(text=phrase, instruct=style + args.emotion.strip(), verbose=False)
    m = load_model(str(path))
    m.config.talker_config.spk_is_dialect['eric'] = False
    speaker_mix(m, mix, speaker, mx)
    mx.random.seed(seed)
    parts = []
    for chunk in m.generate_custom_voice(**options):
        if chunk.sample_rate != 24000:
            raise ValueError('模型采样率与试演不一致')
        parts.append(np.asarray(chunk.audio, dtype=np.float32).ravel())
    samples = np.concatenate(parts)
    if not samples.size or not np.isfinite(samples).all() or np.max(np.abs(samples)) < .0001:
        raise ValueError('未生成有效音频')
    pcm = (np.clip(samples, -.999, .999) * 32767).astype('<i2').tobytes()
    factor = 2 ** (pitch / 12)
    filters = f'asetrate=24000*{factor:.12f},aresample=24000,atempo={1/factor:.12f}' if pitch else 'anull'
    out.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        wav = Path(tmp) / 'line.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 's16le', '-ar', '24000', '-ac', '1',
                        '-i', 'pipe:0', '-af', filters, '-c:a', 'pcm_s16le', str(wav)],
                       input=pcm, check=True)
        with wave.open(str(wav), 'rb') as fp:
            seconds = fp.getnframes() / fp.getframerate()
        data = dict(role=args.role, voice_id=role['id'], model=path.name, mix=mix, seed=seed, pitch=pitch,
                    style=style, emotion=args.emotion, original_text=args.text, **options,
                    filter=filters, sample_rate=24000, duration_s=seconds,
                    sha256=hashlib.sha256(wav.read_bytes()).hexdigest())
        meta = wav.with_suffix('.json')
        meta.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        wav.replace(out)
        meta.replace(sidecar)
    print(f'{args.role}  {seconds:.3f} 秒  {out}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--role', required=True)
    parser.add_argument('--text', required=True)
    parser.add_argument('--emotion', default='')
    parser.add_argument('--take',type=int,help='复试02同一参考下的另一次采样种子')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--config', type=Path, default=LIB)
    parser.add_argument('--model', type=Path, default=os.getenv('XIYOU_VOICE_MODEL', str(CACHE)))
    try:
        render(parser.parse_args())
    except (OSError, ValueError, KeyError, ImportError, subprocess.CalledProcessError) as e:
        parser.error(str(e))
