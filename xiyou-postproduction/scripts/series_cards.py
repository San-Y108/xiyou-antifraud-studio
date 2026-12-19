"""Render the two bookends of a Ping'an Jiaoda episode. Python 3, Pillow, FFmpeg."""
import argparse
import tempfile
import json
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageChops

assets = Path(__file__).resolve().parents[1] / 'assets' / 'series'
parser = argparse.ArgumentParser()
parser.add_argument('episode', type=Path)
parser.add_argument('output', type=Path)
parser.add_argument('--song', default='/System/Library/Fonts/Supplemental/Songti.ttc')
parser.add_argument('--sans', default='/System/Library/Fonts/STHeiti Medium.ttc')
args = parser.parse_args()
data = json.loads(args.episode.read_text(encoding="utf-8-sig"))
if data.get("verse_order") != "row-major":
    parser.error("新版仅接收 verse_order 为 row-major 的配置。旧版按列填写的四句须先转为阅读顺序。")
if not isinstance(data.get("couplet"),list) or not isinstance(data.get("verse"),list):
    parser.error("回目与偈语必须是列表")
if not data.get("topic","").strip() or not data.get("credit","溥渊学院 严同学").strip():
    parser.error("请填写主题和署名")
if any(not isinstance(v,str) or not v.strip() for v in [data.get('chapter'), *data.get('couplet',[]), *data.get('verse',[])]):
    parser.error("请先补齐回数、回目和偈语")
for font in (args.song,args.sans):
    if not Path(font).is_file():
        parser.error("找不到字体，请用 --song 和 --sans 指向可用中文字体")
if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
    parser.error("请使用全新或空的输出目录，避免覆盖已审版本")
size = (720, 1280)
ink = '#492420'
messages = {
    '退费': ['退费客服先核实','陌生APP不下载','屏幕共享不开启'],
    '刷单': ['不扫色情引流码','不做刷单返利单'],
    '公检法': ['公检法不电话办案','更没有“安全账户”'],
    '熟人借钱': ['熟人借钱先挂断','用原号码回拨核实'],
}
warning = data.get('warning') or messages.get(data['topic'])
if not isinstance(warning,list) or not 1 <= len(warning) <= 4:
    parser.error('请提供 1 至 4 行本集提醒 warning')
if len(data['couplet']) != 2 or len(data['verse']) != 4:
    parser.error('回目需两行，偈语需四句，按左上、右上、左下、右下填写')
credit = '本视频含AI生成内容｜制作：' + data.get('credit','溥渊学院 严同学')
if not all(isinstance(w,str) and w.strip() and '\n' not in w for w in warning):
    parser.error('自定义提醒每项应为单行非空文字')
def write(im, pos, words, pts, width, color=ink, sans=False):
    if not words.strip() or '\n' in words:
        raise ValueError('文字不能为空或换行')
    draw = ImageDraw.Draw(im)
    for n in range(pts, 19, -1):
        face = ImageFont.truetype(args.sans if sans else args.song, n)
        if draw.textlength(words, font=face) <= width:
            draw.text(pos, words, font=face, fill=color, anchor='lt' if sans else 'mt')
            return
    raise ValueError('请缩短该行文字：'+words)

def book(title):
    im = Image.open(assets/'blank-book.png').convert('RGB')
    draw = ImageDraw.Draw(im)
    if title:
        write(im,(360,338),'真假西游记',70,610)
        write(im,(360,484),data['chapter'],44,550)
        draw.line((136,583,584,583),ink,2)
        for y,words in zip((674,786),data['couplet']):
            write(im,(360,y),words,49,610)
    else:
        write(im,(360,344),'西游真经',70,550)
        for y in (465,755):
            draw.line((136,y,584,y),ink,2)
        for pos,words in zip([(194,538),(528,538),(194,634),(528,634)],data['verse']):
            write(im,pos,words.rstrip('；;，。'),48,290)
    return im

def intro():
    turn = subprocess.check_output(['ffmpeg','-v','error','-i',str(assets/'turn.mp4'),'-f','rawvideo','-pix_fmt','rgb24','-'])
    length = 720*1280*3
    if len(turn) != 47*length:
        raise ValueError('翻页素材帧数异常')
    for i in range(47):
        yield turn[i*length:(i+1)*length]
    blank = Image.open(assets/'blank-book.png').convert('RGB')
    title = book(True)
    for i in range(100):
        yield Image.blend(blank,title,min(1,(i+1)/10)).tobytes()

def outro():
    verse = book(False).tobytes()
    for i in range(150):
        yield verse
    card = Image.new('RGB',size,'#f7f2e8')
    logo = Image.open(assets/'logo.png').convert('RGBA').crop((510,0,1030,120))
    logo.putalpha(ImageChops.invert(logo.getchannel('G')))
    logo = logo.resize((600,138),Image.Resampling.LANCZOS)
    card.paste(logo,(60,318),logo)
    write(card,(40,1153),credit,23,640,'#575047',True)
    stages = []
    for i,words in enumerate(['平安交大提醒您：'] + warning):
        updated = card.copy()
        if i == 0:
            write(updated,(100,590),words,39,560,'#822331',True)
        else:
            write(updated,(100,675+57*(i-1)),words,34,560,'#31343a',True)
        stages.append((.15 if i==0 else .95+(i-1)*1.1,card,updated))
        card = updated
    for i in range(240):
        for start,before,after in stages:
            if i/30 < start+.55:
                yield Image.blend(before,after,max(0,(i/30-start)/.55)).tobytes()
                break
        else:
            yield card.tobytes()

args.output.parent.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix=".series-",dir=args.output.parent) as work:
    staging = Path(work)/"cards"
    staging.mkdir()
    for name,frames in [('intro',intro()),('outro',outro())]:
        target = staging/(name+'.mp4')
        temp = target.with_suffix('.part.mp4')
        cmd = ['ffmpeg','-y','-v','error','-f','rawvideo','-pixel_format','rgb24','-video_size','720x1280','-framerate','30','-i','-','-i',str(assets/(name+'.wav')),'-c:v','libx264','-crf','16','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart',str(temp)]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as process:
            for frame in frames:
                process.stdin.write(frame)
            process.stdin.close()
            if process.wait():
                raise RuntimeError('片头片尾生成失败')
        temp.replace(target)

    for label,count in [('intro',147),('outro',390)]:
        path = staging/(label+'.mp4')
        info = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))['streams']
        v=next(item for item in info if item['codec_type']=='video')
        a=next(item for item in info if item['codec_type']=='audio')
        if int(v['nb_frames'])!=count or (v['width'],v['height'])!=(720,1280) or abs(float(a['duration'])-count/30)>.06:
            raise RuntimeError('模板尺寸、帧数或音乐长度异常')
    if args.output.exists() and any(args.output.iterdir()):
        raise FileExistsError(args.output)
    if args.output.exists():args.output.rmdir()
    staging.rename(args.output)
