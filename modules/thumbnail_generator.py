import os
from PIL import Image, ImageEnhance, ImageFilter, ImageDraw, ImageFont, ImageOps
import numpy as np

def create_split_screen(img1_path: str, img2_path: str, target_size=(1280, 720), divider_width=4, divider_color=(255, 255, 255)) -> Image.Image:
    """
    Автоматически собирает сплит-скрин (коллаж 50/50) из двух отдельных фотографий.
    """
    target_w, target_h = target_size
    half_w = target_w // 2

    def crop_half(path):
        im = Image.open(path).convert("RGB")
        ratio = half_w / target_h
        im_ratio = im.width / im.height
        if im_ratio > ratio:
            new_w = int(im.height * ratio)
            off = (im.width - new_w) // 2
            im = im.crop((off, 0, off + new_w, im.height))
        else:
            new_h = int(im.width / ratio)
            off = int((im.height - new_h) * 0.25)
            off = max(0, min(off, im.height - new_h))
            im = im.crop((0, off, im.width, off + new_h))
        return im.resize((half_w, target_h), Image.Resampling.LANCZOS)

    left_img = crop_half(img1_path)
    right_img = crop_half(img2_path)

    collage = Image.new("RGB", target_size)
    collage.paste(left_img, (0, 0))
    collage.paste(right_img, (half_w, 0))

    if divider_width > 0:
        draw = ImageDraw.Draw(collage)
        x_start = half_w - divider_width // 2
        draw.rectangle([x_start, 0, x_start + divider_width, target_h], fill=divider_color)

    return collage


def create_thumbnail_style_1(
    input_image_path: str,
    output_image_path: str,
    line1_text: str = "ПОГ*БИЛ РАДИ",
    line2_text: str = "ЛЮБОВНИЦЫ И ДЕНЕГ",
    font_choice: str = "ariblk",
    glow_color=(255, 20, 20),
    target_size=(1280, 720)
):
    """
    Стиль №1: Драматический мрачный True Crime
    - Ч/б затемненный фон
    - Цветные герои с красным неоновым ореолом
    - Плавный черный градиент снизу
    - Яркий неоновый алый + белый текст Arial Black
    """
    img = Image.open(input_image_path).convert("RGBA")
    target_w, target_h = target_size
    img_ratio = img.width / img.height
    target_ratio = target_w / target_h

    if img_ratio > target_ratio:
        new_w = int(img.height * target_ratio)
        offset = (img.width - new_w) // 2
        img = img.crop((offset, 0, offset + new_w, img.height))
    else:
        new_h = int(img.width / target_ratio)
        offset = int((img.height - new_h) * 0.25)
        offset = max(0, min(offset, img.height - new_h))
        img = img.crop((0, offset, img.width, offset + new_h))

    img = img.resize(target_size, Image.Resampling.LANCZOS)

    try:
        import rembg
        session = rembg.new_session("u2netp")
        foreground = rembg.remove(img, session=session)
    except (ImportError, Exception):
        foreground = img

    bg_gray = ImageOps.grayscale(img.convert("RGB")).convert("RGB")
    bg_dark = ImageEnhance.Brightness(bg_gray).enhance(0.42)
    bg_contrast = ImageEnhance.Contrast(bg_dark).enhance(1.35)
    bg_blur = bg_contrast.filter(ImageFilter.GaussianBlur(radius=4)).convert("RGBA")

    alpha = foreground.split()[3]
    red_layer = Image.new("RGBA", target_size, (*glow_color, 255))
    glow_wide = alpha.filter(ImageFilter.GaussianBlur(radius=30))
    glow_tight = alpha.filter(ImageFilter.GaussianBlur(radius=8))

    w_arr = np.array(glow_wide, dtype=np.float32)
    t_arr = np.array(glow_tight, dtype=np.float32)
    combined = np.clip(w_arr * 0.95 + t_arr * 1.5, 0, 255).astype(np.uint8)
    glow_mask = Image.fromarray(combined)

    glow_layer = Image.new("RGBA", target_size, (0, 0, 0, 0))
    glow_layer.paste(red_layer, (0, 0), glow_mask)

    fg_rgb = foreground.convert("RGB")
    fg_contrast = ImageEnhance.Contrast(fg_rgb).enhance(1.15)
    fg_sharp = ImageEnhance.Sharpness(fg_contrast).enhance(1.3)
    fg_final = fg_sharp.convert("RGBA")
    fg_final.putalpha(alpha)

    composite = Image.alpha_composite(bg_blur, glow_layer)
    composite = Image.alpha_composite(composite, fg_final)

    grad = Image.new("RGBA", target_size, (0, 0, 0, 0))
    draw_grad = ImageDraw.Draw(grad)
    start_y = int(target_h * 0.48)
    for y in range(start_y, target_h):
        p = (y - start_y) / (target_h - start_y)
        a = int(255 * (p ** 1.25))
        draw_grad.line([(0, y), (target_w, y)], fill=(0, 0, 0, a))

    composite = Image.alpha_composite(composite, grad)

    font_file = "C:/Windows/Fonts/ariblk.ttf"
    draw = ImageDraw.Draw(composite)
    max_w = int(target_w * 0.92)

    font_size = 72
    for s in range(76, 38, -2):
        f = ImageFont.truetype(font_file, s)
        w1 = draw.textlength(line1_text, font=f)
        w2 = draw.textlength(line2_text, font=f)
        if max(w1, w2) <= max_w:
            font_size = s
            font = f
            break

    bbox1 = draw.textbbox((0, 0), line1_text, font=font)
    h1 = bbox1[3] - bbox1[1]
    bbox2 = draw.textbbox((0, 0), line2_text, font=font)
    h2 = bbox2[3] - bbox2[1]

    spacing = int(font_size * 0.22)
    total_h = h1 + h2 + spacing
    y_start = target_h - int(target_h * 0.055) - total_h

    def draw_thick(text, y, fill_col):
        bbox = draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        x = (target_w - w) // 2
        draw.text((x, y), text, font=font, fill=(0, 0, 0), stroke_width=6, stroke_fill=(0, 0, 0))
        draw.text((x, y), text, font=font, fill=fill_col, stroke_width=2, stroke_fill=fill_col)

    draw_thick(line1_text.upper(), y_start, (255, 20, 45, 255))
    draw_thick(line2_text.upper(), y_start + h1 + spacing, (255, 255, 255, 255))

    final_output = composite.convert("RGB")
    os.makedirs(os.path.dirname(os.path.abspath(output_image_path)), exist_ok=True)
    final_output.save(output_image_path, "JPEG", quality=95)
    return output_image_path


def create_thumbnail_style_2_collage(
    input_image_or_tuple,
    output_image_path: str,
    line1_text: str = "ИДЕАЛЬНЫЙ ОТЕЦ",
    line2_text: str = "ОКАЗАЛСЯ Д*ШЕГУБ",
    text_color=(255, 230, 0),
    target_size=(1280, 720)
):
    """
    Стиль №2: Коллаж (Сплит-скрин) + Желтый текст с 8px черной обводкой снизу
    """
    target_w, target_h = target_size

    if isinstance(input_image_or_tuple, (list, tuple)) and len(input_image_or_tuple) == 2:
        img = create_split_screen(input_image_or_tuple[0], input_image_or_tuple[1], target_size=target_size)
    else:
        path = input_image_or_tuple[0] if isinstance(input_image_or_tuple, (list, tuple)) else input_image_or_tuple
        im = Image.open(path).convert("RGB")
        img = im.resize(target_size, Image.Resampling.LANCZOS)

    enh_contrast = ImageEnhance.Contrast(img).enhance(1.12)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.08)
    base_img = ImageEnhance.Sharpness(enh_color).enhance(1.30)

    font_file = "C:/Windows/Fonts/ariblk.ttf"

    grad = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    d_grad = ImageDraw.Draw(grad)
    start_y = int(target_h * 0.48)
    for y in range(start_y, target_h):
        p = (y - start_y) / (target_h - start_y)
        a = int(225 * (p ** 1.3))
        d_grad.line([(0, y), (target_w, y)], fill=(0, 0, 0, a))

    comp = Image.alpha_composite(base_img.convert("RGBA"), grad)
    draw = ImageDraw.Draw(comp)

    max_w = int(target_w * 0.92)
    font_size = 72
    for s in range(76, 42, -2):
        f = ImageFont.truetype(font_file, s)
        w1 = draw.textlength(line1_text, font=f)
        w2 = draw.textlength(line2_text, font=f)
        if max(w1, w2) <= max_w:
            font_size = s
            font = f
            break

    bbox1 = draw.textbbox((0, 0), line1_text, font=font)
    h1 = bbox1[3] - bbox1[1]
    bbox2 = draw.textbbox((0, 0), line2_text, font=font)
    h2 = bbox2[3] - bbox2[1]

    spacing = int(font_size * 0.20)
    total_h = h1 + h2 + spacing
    y_start = target_h - int(target_h * 0.05) - total_h

    def draw_yellow_bold(text, y):
        bbox = draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        x = (target_w - w) // 2
        draw.text((x, y), text, font=font, fill=(0, 0, 0), stroke_width=8, stroke_fill=(0, 0, 0))
        draw.text((x, y), text, font=font, fill=text_color, stroke_width=2, stroke_fill=text_color)

    draw_yellow_bold(line1_text.upper(), y_start)
    draw_yellow_bold(line2_text.upper(), y_start + h1 + spacing)

    final_output = comp.convert("RGB")
    os.makedirs(os.path.dirname(os.path.abspath(output_image_path)), exist_ok=True)
    final_output.save(output_image_path, "JPEG", quality=95)
    return output_image_path

def create_thumbnail_style_3(
    face_img_path: str,
    item_left_path: str,
    item_right_path: str,
    output_image_path: str,
    line1_text: str = "БАНДА ПОДРОСТКОВ",
    line2_text: str = "СТАЛА КИЛЛЕРАМИ",
    font_file: str = "C:/Windows/Fonts/impact.ttf",
    target_size=(1280, 720)
):
    """
    Стиль №3: Центральное лицо героя + 2 предмета улики/преступления по бокам
    - Черная плашка сверху с ярко-желтым текстом
    - Слева: предмет 1
    - Справа: предмет 2
    - По центру: вырезанный силуэт героя с глубокой тенью
    """
    target_w, target_h = target_size

    # 1. Рассчитываем верхнюю плашку под текст
    test_draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    font_size = 72
    font = ImageFont.truetype(font_file, font_size)

    for s in range(78, 44, -2):
        f = ImageFont.truetype(font_file, s)
        w1 = test_draw.textlength(line1_text, font=f)
        w2 = test_draw.textlength(line2_text, font=f)
        if max(w1, w2) <= int(target_w * 0.94):
            font_size = s
            font = f
            break

    bbox1 = test_draw.textbbox((0, 0), line1_text, font=font)
    h1 = bbox1[3] - bbox1[1]
    bbox2 = test_draw.textbbox((0, 0), line2_text, font=font)
    h2 = bbox2[3] - bbox2[1]

    spacing = int(font_size * 0.14)
    pad_top = 18
    pad_bottom = 18
    banner_h = pad_top + h1 + spacing + h2 + pad_bottom

    # 2. Подготовка фоновых предметов (левый и правый)
    bg_h = target_h - banner_h
    half_w = target_w // 2

    def prep_item(path, w, h):
        im = Image.open(path).convert("RGB")
        ratio = w / h
        im_r = im.width / im.height
        if im_r > ratio:
            nw = int(im.height * ratio)
            off = (im.width - nw) // 2
            im = im.crop((off, 0, off + nw, im.height))
        else:
            nh = int(im.width / ratio)
            off = (im.height - nh) // 2
            im = im.crop((0, off, im.width, off + nh))
        im = im.resize((w, h), Image.Resampling.LANCZOS)
        im = ImageEnhance.Contrast(im).enhance(1.15)
        im = ImageEnhance.Brightness(im).enhance(0.75)
        return im

    left_bg = prep_item(item_left_path, half_w, bg_h)
    right_bg = prep_item(item_right_path, half_w, bg_h)

    canvas = Image.new("RGB", (target_w, target_h), (10, 10, 10))
    canvas.paste(left_bg, (0, banner_h))
    canvas.paste(right_bg, (half_w, banner_h))

    d_canvas = ImageDraw.Draw(canvas)
    d_canvas.line([(half_w, banner_h), (half_w, target_h)], fill=(0, 0, 0), width=3)

    # 3. Сегментация лица героя
    face_raw = Image.open(face_img_path).convert("RGBA")
    try:
        import rembg
        session = rembg.new_session("u2netp")
        fg_face = rembg.remove(face_raw, session=session)
    except (ImportError, Exception):
        fg_face = face_raw

    face_target_h = int(bg_h * 1.28)
    face_scale = face_target_h / fg_face.height
    face_w = int(fg_face.width * face_scale)
    fg_face = fg_face.resize((face_w, face_target_h), Image.Resampling.LANCZOS)

    fg_rgb = fg_face.convert("RGB")
    fg_rgb = ImageEnhance.Contrast(fg_rgb).enhance(1.18)
    fg_rgb = ImageEnhance.Sharpness(fg_rgb).enhance(1.35)
    fg_face_enh = fg_rgb.convert("RGBA")
    fg_face_enh.putalpha(fg_face.split()[3])

    face_x = (target_w - face_w) // 2
    face_y = target_h - face_target_h

    face_alpha = fg_face_enh.split()[3]
    shadow_mask = face_alpha.filter(ImageFilter.GaussianBlur(radius=18))
    shadow_layer = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    shadow_black = Image.new("RGBA", (face_w, face_target_h), (0, 0, 0, 210))
    shadow_layer.paste(shadow_black, (face_x, face_y), shadow_mask)

    comp = Image.alpha_composite(canvas.convert("RGBA"), shadow_layer)
    comp.paste(fg_face_enh, (face_x, face_y), fg_face_enh)

    # 4. Верхняя черная плашка и желтый текст
    draw = ImageDraw.Draw(comp)
    draw.rectangle([0, 0, target_w, banner_h], fill=(12, 12, 12, 255))

    def draw_line(text, y):
        bbox = draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        x = (target_w - w) // 2
        draw.text((x, y), text, font=font, fill=(255, 230, 0, 255))

    draw_line(line1_text.upper(), pad_top)
    draw_line(line2_text.upper(), pad_top + h1 + spacing)

    final_output = comp.convert("RGB")
    os.makedirs(os.path.dirname(os.path.abspath(output_image_path)), exist_ok=True)
    final_output.save(output_image_path, "JPEG", quality=95)
    return output_image_path


def _fit_cover_crop(img: Image.Image, target_w: int, target_h: int, focus_y: float = 0.22) -> Image.Image:
    """Масштабирует и кадрирует изображение под заданный размер, сохраняя верхнюю часть (лица/головы)."""
    img = img.convert("RGB")
    ratio = target_w / target_h
    im_ratio = img.width / img.height
    if im_ratio > ratio:
        new_w = int(img.height * ratio)
        off = (img.width - new_w) // 2
        img = img.crop((off, 0, off + new_w, img.height))
    else:
        new_h = int(img.width / ratio)
        off = int((img.height - new_h) * focus_y)
        off = max(0, min(off, img.height - new_h))
        img = img.crop((0, off, img.width, off + new_h))
    return img.resize((target_w, target_h), Image.Resampling.LANCZOS)


def _load_best_font(candidates, size: int) -> ImageFont.FreeTypeFont:
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def create_sleep_lore_thumb_1_dual(
    left_img_path: str,
    right_img_path: str,
    output_image_path: str,
    top_word: str = "ЛОР",
    mid_word: str = "для",
    bot_word: str = "СНА",
    target_size=(1280, 720),
) -> str:
    """
    Стиль «Лор для сна #1»: 2 крупных портрета слева и справа + тёмная дымка по центру
    + золотой антиквенный заголовок 'ЛОР / для / СНА'.
    """
    w, h = target_size
    half_w = w // 2

    left = _fit_cover_crop(Image.open(left_img_path), half_w + 60, h, focus_y=0.18)
    right = _fit_cover_crop(Image.open(right_img_path), half_w + 60, h, focus_y=0.18)

    left = ImageEnhance.Contrast(left).enhance(1.15)
    right = ImageEnhance.Contrast(right).enhance(1.15)

    canvas = Image.new("RGBA", (w, h), (8, 8, 10, 255))
    canvas.paste(left.crop((0, 0, half_w, h)), (0, 0))
    canvas.paste(right.crop((60, 0, half_w + 60, h)), (half_w, 0))

    # Плавная тёмная дымка по центру (чтобы 2 кадра слились и текст читался идеально)
    xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)
    center_dark = np.exp(-((xs / 0.24) ** 2)) * 245.0
    # Небольшое затемнение по краям (виньетка)
    edge_dark = (np.abs(xs) ** 3.2) * 110.0
    alpha_row = np.clip(center_dark + edge_dark, 0, 248).astype(np.uint8)
    alpha_2d = np.tile(alpha_row, (h, 1))

    shadow_overlay = Image.new("RGBA", (w, h), (10, 9, 8, 255))
    shadow_overlay.putalpha(Image.fromarray(alpha_2d))
    comp = Image.alpha_composite(canvas, shadow_overlay)

    # Лёгкие тёплые искры у центра
    rng = np.random.default_rng(42)
    sparks = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sparks)
    for _ in range(38):
        sx = int(w * 0.5 + rng.normal(0, w * 0.14))
        sy = int(rng.uniform(h * 0.15, h * 0.92))
        sr = int(rng.integers(1, 4))
        sa = int(rng.integers(70, 190))
        sd.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 175, 65, sa))
    sparks = sparks.filter(ImageFilter.GaussianBlur(radius=1.2))
    comp = Image.alpha_composite(comp, sparks)

    # Типографика в стиле фэнтези-антиквы (Palatino / Georgia)
    serif_fonts = [
        "C:/Windows/Fonts/palab.ttf",
        "C:/Windows/Fonts/georgiab.ttf",
        "C:/Windows/Fonts/cambriab.ttf",
        "C:/Windows/Fonts/timesbd.ttf",
    ]
    f_top = _load_best_font(serif_fonts, 96)
    f_mid = _load_best_font(serif_fonts, 52)
    f_bot = _load_best_font(serif_fonts, 108)

    lines = [
        (top_word.strip(), f_top, (245, 196, 81, 255)),
        (mid_word.strip(), f_mid, (242, 234, 218, 255)),
        (bot_word.strip(), f_bot, (248, 224, 158, 255)),
    ]
    lines = [ln for ln in lines if ln[0]]

    if lines:
        tmp_draw = ImageDraw.Draw(comp)
        heights = []
        widths = []
        for txt, fnt, _ in lines:
            bb = tmp_draw.textbbox((0, 0), txt, font=fnt)
            widths.append(bb[2] - bb[0])
            heights.append(bb[3] - bb[1])

        gap = 18
        total_h = sum(heights) + gap * (len(lines) - 1)
        cur_y = (h - total_h) // 2 - 10

        txt_shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(txt_shadow)
        y_tmp = cur_y
        for (txt, fnt, _), tw, th in zip(lines, widths, heights):
            tx = (w - tw) // 2
            sdraw.text((tx + 3, y_tmp + 5), txt, font=fnt, fill=(0, 0, 0, 235), stroke_width=4, stroke_fill=(0, 0, 0, 235))
            y_tmp += th + gap
        txt_shadow = txt_shadow.filter(ImageFilter.GaussianBlur(radius=6))
        comp = Image.alpha_composite(comp, txt_shadow)

        draw = ImageDraw.Draw(comp)
        y_tmp = cur_y
        for (txt, fnt, col), tw, th in zip(lines, widths, heights):
            tx = (w - tw) // 2
            draw.text((tx, y_tmp), txt, font=fnt, fill=col, stroke_width=2, stroke_fill=(20, 14, 6, 220))
            y_tmp += th + gap

    os.makedirs(os.path.dirname(os.path.abspath(output_image_path)), exist_ok=True)
    comp.convert("RGB").save(output_image_path, "JPEG", quality=95)
    return output_image_path


def create_sleep_lore_thumb_2_quad(
    image_paths: list,
    output_image_path: str,
    line1_text: str = "ПОЛНАЯ ИСТОРИЯ",
    line2_text: str = "СИЛЬМАРИЛЛИОНА",
    target_size=(1280, 720),
) -> str:
    """
    Стиль «Лор для сна #2»: 4 вертикальных портрета с рваными белыми разделителями
    + тёмный нижний градиент + белый/красный крупный заголовок.
    """
    w, h = target_size
    paths = list(image_paths)
    while len(paths) < 4:
        paths.append(paths[-1])
    paths = paths[:4]

    col_w = w // 4
    canvas = Image.new("RGBA", (w, h), (10, 10, 12, 255))
    for i, p in enumerate(paths):
        panel = _fit_cover_crop(Image.open(p), col_w, h, focus_y=0.20)
        panel = ImageEnhance.Contrast(panel).enhance(1.16)
        canvas.paste(panel.convert("RGBA"), (i * col_w, 0))

    # Рваные вертикальные разделители (3 шва)
    rng = np.random.default_rng(101)
    draw = ImageDraw.Draw(canvas)
    for seam_idx in range(1, 4):
        cx = seam_idx * col_w
        pts = []
        for y in range(0, h + 16, 14):
            pts.append((cx + int(rng.integers(-5, 6)), y))
        for k in range(len(pts) - 1):
            draw.line([pts[k], pts[k + 1]], fill=(242, 240, 236, 235), width=6)

    # Градиент снизу для читаемости текста
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    start_y = int(h * 0.48)
    for y in range(start_y, h):
        p = (y - start_y) / (h - start_y)
        a = int(240 * (p ** 1.25))
        gdraw.line([(0, y), (w, y)], fill=(6, 6, 8, a))
    comp = Image.alpha_composite(canvas, grad)

    bold_fonts = ["C:/Windows/Fonts/ariblk.ttf", "C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf"]
    f1 = _load_best_font(bold_fonts, 52)
    f2 = _load_best_font(bold_fonts, 86)

    d = ImageDraw.Draw(comp)
    l1 = line1_text.strip().upper()
    l2 = line2_text.strip().upper()

    # Подгоняем размер 2-й строки, чтобы точно поместилась по ширине
    sz2 = 86
    while sz2 > 42:
        f2 = _load_best_font(bold_fonts, sz2)
        bb2 = d.textbbox((0, 0), l2, font=f2)
        if (bb2[2] - bb2[0]) <= w - 70:
            break
        sz2 -= 4

    bb1 = d.textbbox((0, 0), l1, font=f1)
    bb2 = d.textbbox((0, 0), l2, font=f2)
    w1, h1 = bb1[2] - bb1[0], bb1[3] - bb1[1]
    w2, h2 = bb2[2] - bb2[0], bb2[3] - bb2[1]

    y2 = h - h2 - 34
    y1 = y2 - h1 - 14

    if l1:
        d.text(((w - w1) // 2, y1), l1, font=f1, fill=(255, 255, 255, 255), stroke_width=5, stroke_fill=(0, 0, 0, 245))
    if l2:
        d.text(((w - w2) // 2, y2), l2, font=f2, fill=(235, 24, 24, 255), stroke_width=6, stroke_fill=(0, 0, 0, 250))

    os.makedirs(os.path.dirname(os.path.abspath(output_image_path)), exist_ok=True)
    comp.convert("RGB").save(output_image_path, "JPEG", quality=95)
    return output_image_path


def create_sleep_lore_thumb_3_hero(
    input_image_path: str,
    output_image_path: str,
    top_text: str = "2 ЧАСА",
    text_color=(232, 22, 22),
    target_size=(1280, 720),
) -> str:
    """
    Стиль «Лор для сна #3»: Один атмосферный кадр на весь экран + огромный красный заголовок сверху ('2 ЧАСА' / '100 ФАКТОВ').
    """
    w, h = target_size
    bg = _fit_cover_crop(Image.open(input_image_path), w, h, focus_y=0.30)
    bg = ImageEnhance.Contrast(bg).enhance(1.18).convert("RGBA")

    # Мягкое затемнение сверху под текст
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    end_y = int(h * 0.42)
    for y in range(0, end_y):
        p = 1.0 - (y / end_y)
        a = int(195 * (p ** 1.3))
        gdraw.line([(0, y), (w, y)], fill=(4, 6, 12, a))
    comp = Image.alpha_composite(bg, grad)

    bold_fonts = ["C:/Windows/Fonts/ariblk.ttf", "C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf"]
    txt = top_text.strip().upper()
    d = ImageDraw.Draw(comp)
    sz = 148
    while sz > 56:
        fnt = _load_best_font(bold_fonts, sz)
        bb = d.textbbox((0, 0), txt, font=fnt)
        if (bb[2] - bb[0]) <= w - 90:
            break
        sz -= 6

    bb = d.textbbox((0, 0), txt, font=fnt)
    tw = bb[2] - bb[0]
    tx = (w - tw) // 2
    ty = 26

    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sd.text((tx, ty + 6), txt, font=fnt, fill=(0, 0, 0, 235), stroke_width=8, stroke_fill=(0, 0, 0, 235))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=8))
    comp = Image.alpha_composite(comp, shadow_layer)

    d = ImageDraw.Draw(comp)
    d.text((tx, ty), txt, font=fnt, fill=(*text_color, 255), stroke_width=4, stroke_fill=(15, 0, 0, 230))

    os.makedirs(os.path.dirname(os.path.abspath(output_image_path)), exist_ok=True)
    comp.convert("RGB").save(output_image_path, "JPEG", quality=95)
    return output_image_path


def create_ussr_doc_thumb(
    image_path: str,
    output_image_path: str,
    yellow_text: str = "«ОНИ НЕ ПРАВИЛЬНО\nУСЛЫШАЛИ ПРИКАЗ!»",
    white_text: str = "КАК ОДНА ОШИБКА\nСПАСЛА ФРОНТ?",
    red_banner: str = "",
    arrow_mode: str = "arrow",
    target_size=(1280, 720),
) -> str:
    """
    Стиль 4 «СССР Документалка»: контрастное Ч/Б архивное фото слева,
    красная стрелка или обводка, тёмная подложка справа и крупный жёлто-белый кликбейт-текст.
    """
    w, h = target_size
    bg = _fit_cover_crop(Image.open(image_path), w, h, focus_y=0.22).convert("L")
    bg = ImageEnhance.Contrast(bg).enhance(1.28).convert("RGBA")

    # Тёмный градиент справа под плотный текст
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    start_x = int(w * 0.34)
    for x in range(start_x, w):
        p = (x - start_x) / max(1, (w - start_x))
        a = int(235 * (p ** 0.75))
        gdraw.line([(x, 0), (x, h)], fill=(6, 6, 8, a))
    comp = Image.alpha_composite(bg, grad)

    d = ImageDraw.Draw(comp)
    # Красная стрелка или круг на левой части фото
    if arrow_mode == "arrow":
        d.line([(160, 560), (380, 320)], fill=(230, 22, 22, 255), width=16)
        d.polygon([(405, 292), (332, 316), (376, 362)], fill=(230, 22, 22, 255))
    elif arrow_mode == "circle":
        d.ellipse([95, 110, 505, 595], outline=(230, 22, 22, 255), width=14)

    bold_fonts = [
        "assets/fonts/Oswald.ttf",
        "C:/Windows/Fonts/impact.ttf",
        "C:/Windows/Fonts/ariblk.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    font_main = _load_best_font(bold_fonts, 66)
    font_sub = _load_best_font(bold_fonts, 58)
    font_ban = _load_best_font(bold_fonts, 46)

    def _wrap(txt: str, font, max_w: int):
        out_lines = []
        for raw_line in txt.strip().upper().splitlines():
            words = raw_line.split()
            cur = ""
            for wd in words:
                cand = f"{cur} {wd}".strip()
                bb = d.textbbox((0, 0), cand, font=font)
                if (bb[2] - bb[0]) <= max_w or not cur:
                    cur = cand
                else:
                    out_lines.append(cur)
                    cur = wd
            if cur:
                out_lines.append(cur)
        return out_lines

    text_x = int(w * 0.45)
    max_tw = w - text_x - 36
    y_cur = 34

    for ln in _wrap(yellow_text, font_main, max_tw):
        d.text((text_x, y_cur), ln, font=font_main, fill=(255, 220, 40, 255), stroke_width=6, stroke_fill=(0, 0, 0, 255))
        y_cur += 74

    y_cur += 14
    for ln in _wrap(white_text, font_sub, max_tw):
        d.text((text_x, y_cur), ln, font=font_sub, fill=(255, 255, 255, 255), stroke_width=6, stroke_fill=(0, 0, 0, 255))
        y_cur += 66

    if red_banner.strip():
        bh = 82
        d.rectangle([0, h - bh, w, h], fill=(195, 18, 18, 255))
        b_txt = red_banner.strip().upper()
        bb = d.textbbox((0, 0), b_txt, font=font_ban)
        bx = max(20, (w - (bb[2] - bb[0])) // 2)
        d.text((bx, h - bh + 15), b_txt, font=font_ban, fill=(255, 255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0, 230))

    os.makedirs(os.path.dirname(os.path.abspath(output_image_path)), exist_ok=True)
    comp.convert("RGB").save(output_image_path, "JPEG", quality=95)
    return output_image_path
