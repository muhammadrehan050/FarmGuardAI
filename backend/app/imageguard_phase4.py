import argparse
import json
from pathlib import Path
import warnings
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_EXT = {'.jpg', '.jpeg', '.png', '.webp'}
MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 12_000_000
MAX_ANALYSIS_SIDE = 1500


def variance_of_laplacian(gray):
    p = np.pad(gray.astype(np.float32), 1, mode='edge')
    v = p[:-2,1:-1] + p[2:,1:-1] + p[1:-1,:-2] + p[1:-1,2:] - 4*p[1:-1,1:-1]
    return float(v.var())


def reject(message):
    return {'status':'error','verdict':'reject','error':message,'warnings':[message]}


def analyze(path, *, max_bytes=MAX_BYTES, min_side=160):
    p = Path(path)
    try:
        if not p.is_file():
            return reject('Image file not found.')
        if p.suffix.lower() not in ALLOWED_EXT:
            return reject('Only JPG, JPEG, PNG and WebP are supported.')
        if p.stat().st_size > max_bytes:
            return reject('Image exceeds configured upload limit.')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(p) as im:
                if im.format not in {'JPEG','PNG','WEBP'}:
                    return reject('Unsupported image content.')
                if im.width * im.height > MAX_PIXELS:
                    return reject('Image exceeds 12 megapixel limit.')
                if getattr(im,'is_animated',False):
                    return reject('Animated images are not supported.')
                im = ImageOps.exif_transpose(im).convert('RGB')
                w,h = im.size
                im.thumbnail((MAX_ANALYSIS_SIDE,MAX_ANALYSIS_SIDE),Image.Resampling.LANCZOS)
                arr = np.array(im)
                gray = np.array(im.convert('L'))
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return reject('Image dimensions exceed safe limits.')
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        return reject('Invalid or corrupted image. Please upload a valid JPG, PNG or WebP.')
    ah,aw = gray.shape
    brightness = float(gray.mean())
    contrast = float(gray.std())
    blur_score = variance_of_laplacian(gray)
    pct_dark = float((gray < 25).mean())
    pct_bright = float((gray > 230).mean())
    rgb = arr.astype(np.float32)
    rg = rgb[:,:,0]-rgb[:,:,1]
    yb = .5*(rgb[:,:,0]+rgb[:,:,1])-rgb[:,:,2]
    colorfulness = float(np.sqrt(rg.var()+yb.var())+.3*np.sqrt(rg.mean()**2+yb.mean()**2))
    rm,cm = gray.mean(axis=1),gray.mean(axis=0)
    def internal_separator_count(mask):
        idx = np.flatnonzero(mask)
        groups = np.split(idx, np.where(np.diff(idx)>1)[0]+1)
        return sum(len(g) for g in groups if len(g)>=3 and g[0]>0 and g[-1]<len(mask)-1)
    rows = internal_separator_count((gray.std(axis=1)<4)&((rm>215)|(rm<35)))
    cols = internal_separator_count((gray.std(axis=0)<4)&((cm>215)|(cm<35)))
    blank = contrast < 1.0
    collage = not blank and (rows >= max(3,ah//120) or cols >= max(3,aw//120))
    quant = (np.array(Image.fromarray(arr).resize((64,64)))//32).reshape(-1,3)
    bins = len(np.unique(quant,axis=0))
    illustration = not blank and bins<45 and colorfulness>20
    low_res = w<min_side or h<min_side
    issues=[]
    if low_res: issues.append('Image resolution too low for reliable analysis.')
    if blank: issues.append('Blank or nearly uniform image detected.')
    if brightness<40: issues.append('Image appears too dark.')
    if brightness>220: issues.append('Image appears overexposed / too bright.')
    if contrast<25: issues.append('Image contrast appears too low.')
    if blur_score<40: issues.append('Image appears blurry.')
    if pct_dark>.55: issues.append('Large dark regions detected.')
    if pct_bright>.55: issues.append('Large bright regions detected.')
    if collage: issues.append('Possible collage / multi-panel image detected.')
    if illustration: issues.append('Possible illustration / non-natural image detected.')
    verdict = 'reject' if low_res or blank or collage else 'review' if issues else 'accept'
    return {'status':'ok','verdict':verdict,'metrics':{'width':w,'height':h,'analysis_width':aw,'analysis_height':ah,'brightness_mean':round(brightness,3),'contrast_std':round(contrast,3),'blur_score':round(blur_score,3),'pct_dark':round(pct_dark,4),'pct_bright':round(pct_bright,4),'colorfulness':round(colorfulness,3),'separator_rows':rows,'separator_cols':cols,'coarse_unique_color_bins':bins},'flags':{'low_resolution':low_res,'blank_image':blank,'collage_signal':collage,'illustration_signal':illustration},'warnings':issues,'note':'Experimental quality heuristics only; does not establish cattle species or clinical validity. Quality screening only; not a species or disease diagnosis.'}


def main():
    ap=argparse.ArgumentParser(description='Standalone FarmGuard ImageGuard v2.')
    ap.add_argument('--image',required=True)
    args=ap.parse_args()
    print(json.dumps(analyze(args.image),indent=2))

if __name__=='__main__':
    main()
