from __future__ import annotations

import base64
import hashlib
import io
import math
import time
import uuid
from collections import OrderedDict
from pathlib import Path

import numpy as np
from flask import Flask, jsonify, render_template, request
from PIL import Image, ImageDraw, ImageFilter


BASE_DIR = Path(__file__).resolve().parent
GENERATED_DIR = BASE_DIR / "static" / "generated"
GENERATED_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
MAX_DIMENSION = 800
PROCESS_CACHE_LIMIT = 12
PROCESS_CACHE: OrderedDict[str, dict[str, object]] = OrderedDict()
SCRAMBLE_CACHE: OrderedDict[str, dict[str, object]] = OrderedDict()
ANALYSIS_CACHE: OrderedDict[str, dict[str, object]] = OrderedDict()
ANIMATION_CACHE: OrderedDict[str, list[str]] = OrderedDict()
STEP_CACHE: OrderedDict[str, list[dict[str, object]]] = OrderedDict()
COMPARISON_CACHE: OrderedDict[str, list[dict[str, object]]] = OrderedDict()
UNSCRAMBLE_CACHE: OrderedDict[str, dict[str, object]] = OrderedDict()
WRONG_KEY_CACHE: OrderedDict[str, dict[str, object]] = OrderedDict()


def data_url_to_array(data_url: str) -> np.ndarray:
    if "," not in data_url:
        raise ValueError("Niepoprawny format obrazu.")
    _, encoded = data_url.split(",", 1)
    image_bytes = base64.b64decode(encoded)
    with Image.open(io.BytesIO(image_bytes)) as image:
        return np.array(image.convert("RGB"), dtype=np.uint8)


def array_to_data_url(array: np.ndarray) -> str:
    image = Image.fromarray(array.astype(np.uint8), mode="RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def array_to_jpeg_data_url(array: np.ndarray, max_dimension: int = 420, quality: int = 72) -> str:
    image = Image.fromarray(array.astype(np.uint8), mode="RGB")
    width, height = image.size
    longest = max(width, height)
    if longest > max_dimension:
        scale = max_dimension / longest
        image = image.resize(
            (
                max(1, int(round(width * scale))),
                max(1, int(round(height * scale))),
            ),
            Image.Resampling.LANCZOS,
        )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def image_to_png_bytes(array: np.ndarray) -> bytes:
    image = Image.fromarray(array.astype(np.uint8), mode="RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def cache_key_for_image(image: np.ndarray) -> str:
    return hashlib.sha256(image.tobytes()).hexdigest()


def get_from_cache(key: str) -> dict[str, object] | None:
    cached = PROCESS_CACHE.get(key)
    if cached is None:
        return None
    PROCESS_CACHE.move_to_end(key)
    return cached


def set_in_cache(key: str, value: dict[str, object]) -> None:
    PROCESS_CACHE[key] = value
    PROCESS_CACHE.move_to_end(key)
    while len(PROCESS_CACHE) > PROCESS_CACHE_LIMIT:
        PROCESS_CACHE.popitem(last=False)


def get_cached_value(cache: OrderedDict, key: str):
    cached = cache.get(key)
    if cached is None:
        return None
    cache.move_to_end(key)
    return cached


def set_cached_value(cache: OrderedDict, key: str, value) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > PROCESS_CACHE_LIMIT:
        cache.popitem(last=False)


def save_named_image(array: np.ndarray, prefix: str) -> str:
    filename = f"{prefix}_{uuid.uuid4().hex[:12]}.png"
    file_path = GENERATED_DIR / filename
    file_path.write_bytes(image_to_png_bytes(array))
    return f"/static/generated/{filename}"


def resize_image_if_needed(image: np.ndarray, max_dimension: int = MAX_DIMENSION) -> np.ndarray:
    height, width = image.shape[:2]
    longest = max(height, width)
    if longest <= max_dimension:
        return image
    scale = max_dimension / longest
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    pil_image = Image.fromarray(image.astype(np.uint8), mode="RGB")
    resized = pil_image.resize((new_width, new_height), Image.Resampling.LANCZOS)
    return np.array(resized, dtype=np.uint8)


def make_seed(key: int, stage: int, label: str) -> int:
    digest = hashlib.sha256(f"{key}:{stage}:{label}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=False)


def make_rng(key: int, stage: int, label: str) -> np.random.Generator:
    return np.random.default_rng(make_seed(key, stage, label))


def build_row_shifts(height: int, width: int, key: int, strength: int) -> np.ndarray:
    rng = make_rng(key, 1, f"rows:{strength}")
    max_shift = max(1, int(width * max(0.05, min(strength, 100) / 100)))
    base = rng.integers(0, max_shift + 1, size=height, endpoint=False)
    wave = ((np.sin(np.linspace(0, math.pi * 4, height)) + 1.0) * (max_shift / 3)).astype(int)
    return (base + wave + key) % max(1, width)


def scramble_stage1(image: np.ndarray, key: int, strength: int) -> np.ndarray:
    shifts = build_row_shifts(image.shape[0], image.shape[1], key, strength)
    transformed = np.empty_like(image)
    for row_index, shift in enumerate(shifts):
        transformed[row_index] = np.roll(image[row_index], int(shift), axis=0)
    return transformed


def unscramble_stage1(image: np.ndarray, key: int, strength: int) -> np.ndarray:
    shifts = build_row_shifts(image.shape[0], image.shape[1], key, strength)
    restored = np.empty_like(image)
    for row_index, shift in enumerate(shifts):
        restored[row_index] = np.roll(image[row_index], -int(shift), axis=0)
    return restored


def build_permutation(length: int, key: int, stage: int) -> np.ndarray:
    rng = make_rng(key, stage, "perm")
    permutation = np.arange(length)
    for index in range(length - 1, 0, -1):
        swap_index = int(rng.integers(0, index + 1))
        permutation[index], permutation[swap_index] = permutation[swap_index], permutation[index]
    return permutation


def scramble_stage2(image: np.ndarray, key: int) -> np.ndarray:
    height, width, channels = image.shape
    flat = image.reshape(height * width, channels)
    permutation = build_permutation(height * width, key, 2)
    return flat[permutation].reshape(height, width, channels)


def unscramble_stage2(image: np.ndarray, key: int) -> np.ndarray:
    height, width, channels = image.shape
    flat = image.reshape(height * width, channels)
    permutation = build_permutation(height * width, key, 2)
    restored = np.empty_like(flat)
    restored[permutation] = flat
    return restored.reshape(height, width, channels)


def scramble_stage3(image: np.ndarray, key: int) -> np.ndarray:
    permuted = scramble_stage2(image, key)
    return ((permuted.astype(np.uint16) + key) % 256).astype(np.uint8)


def unscramble_stage3(image: np.ndarray, key: int) -> np.ndarray:
    unsubstituted = ((image.astype(np.int16) - key) % 256).astype(np.uint8)
    return unscramble_stage2(unsubstituted, key)


def apply_stage(image: np.ndarray, stage: int, key: int, strength: int) -> np.ndarray:
    if stage == 1:
        return scramble_stage1(image, key, strength)
    if stage == 2:
        return scramble_stage2(image, key)
    if stage == 3:
        return scramble_stage3(image, key)
    raise ValueError("Nieznany etap.")


def smoothstep(progress: float | np.ndarray) -> float | np.ndarray:
    progress = np.clip(progress, 0.0, 1.0)
    return progress * progress * (3.0 - 2.0 * progress)


def blend_images(image_a: np.ndarray, image_b: np.ndarray, alpha: float) -> np.ndarray:
    alpha = max(0.0, min(1.0, alpha))
    blended = image_a.astype(np.float32) * (1.0 - alpha) + image_b.astype(np.float32) * alpha
    return np.clip(blended, 0, 255).astype(np.uint8)


def directional_blend(image_a: np.ndarray, image_b: np.ndarray, progress: float) -> np.ndarray:
    height, width = image_a.shape[:2]
    eased = smoothstep(progress)
    feather = max(4, width // 18)
    center = eased * width

    x_positions = np.arange(width, dtype=np.float32)
    alpha_line = np.clip((center - x_positions + feather) / max(1, feather * 2), 0.0, 1.0)
    alpha_line = smoothstep(alpha_line)
    alpha_mask = np.tile(alpha_line, (height, 1))[:, :, None]

    mask_blend = image_a.astype(np.float32) * (1.0 - alpha_mask) + image_b.astype(np.float32) * alpha_mask
    return blend_images(image_a, mask_blend.astype(np.uint8), float(eased))


def partial_permutation(image: np.ndarray, key: int, ratio: float) -> np.ndarray:
    ratio = max(0.0, min(1.0, ratio))
    if ratio <= 0:
        return image.copy()
    if ratio >= 1:
        return scramble_stage2(image, key)

    height, width, channels = image.shape
    flat = image.reshape(height * width, channels)
    permutation = build_permutation(height * width, key, 2)
    partial_count = int(round((height * width) * ratio))
    partial_count = max(0, min(height * width, partial_count))

    transformed = flat.copy()
    if partial_count > 0:
        transformed[:partial_count] = flat[permutation[:partial_count]]
    return transformed.reshape(height, width, channels)


def partial_substitution(image: np.ndarray, key: int, ratio: float) -> np.ndarray:
    ratio = max(0.0, min(1.0, ratio))
    if ratio <= 0:
        return image.copy()
    if ratio >= 1:
        return ((image.astype(np.uint16) + key) % 256).astype(np.uint8)

    height, width, channels = image.shape
    flat = image.reshape(height * width, channels)
    partial_count = int(round((height * width) * ratio))
    partial_count = max(0, min(height * width, partial_count))

    transformed = flat.copy()
    if partial_count > 0:
        transformed[:partial_count] = ((transformed[:partial_count].astype(np.uint16) + key) % 256).astype(np.uint8)
    return transformed.reshape(height, width, channels)


def apply_stage_progress(image: np.ndarray, stage: int, key: int, strength: int, progress: float) -> np.ndarray:
    progress = max(0.0, min(1.0, progress))
    if progress <= 0:
        return image.copy()
    if progress >= 1:
        return apply_stage(image, stage, key, strength)

    if stage == 1:
        return scramble_stage1(image, key, max(1, int(round(strength * progress))))

    if stage == 2:
        return partial_permutation(image, key, progress)

    if stage == 3:
        if progress <= 0.5:
            return partial_permutation(image, key, progress * 2.0)
        permuted = scramble_stage2(image, key)
        return partial_substitution(permuted, key, (progress - 0.5) * 2.0)

    raise ValueError("Nieznany etap progresu.")


def reverse_stage(image: np.ndarray, stage: int, key: int, strength: int) -> np.ndarray:
    if stage == 1:
        return unscramble_stage1(image, key, strength)
    if stage == 2:
        return unscramble_stage2(image, key)
    if stage == 3:
        return unscramble_stage3(image, key)
    raise ValueError("Nieznany etap.")


def ensure_same_shape(original: np.ndarray, other: np.ndarray) -> None:
    if original.shape != other.shape:
        raise ValueError("Obrazy musza miec ten sam rozmiar.")


def grayscale(image: np.ndarray) -> np.ndarray:
    gray = 0.299 * image[:, :, 0] + 0.587 * image[:, :, 1] + 0.114 * image[:, :, 2]
    return gray.astype(np.float64)


def safe_correlation(a: np.ndarray, b: np.ndarray) -> float:
    a_flat = a.reshape(-1)
    b_flat = b.reshape(-1)
    if a_flat.size < 2:
        return 0.0
    if np.std(a_flat) < 1e-9 or np.std(b_flat) < 1e-9:
        return 0.0
    return float(np.corrcoef(a_flat, b_flat)[0, 1])


def pixel_correlation_metrics(image: np.ndarray) -> dict[str, float]:
    gray = grayscale(image)
    horizontal = safe_correlation(gray[:, :-1], gray[:, 1:]) if gray.shape[1] > 1 else 0.0
    vertical = safe_correlation(gray[:-1, :], gray[1:, :]) if gray.shape[0] > 1 else 0.0
    return {
        "horizontal": horizontal,
        "vertical": vertical,
    }


def histogram(image: np.ndarray) -> list[int]:
    gray = grayscale(image).astype(np.uint8).reshape(-1)
    hist, _ = np.histogram(gray, bins=256, range=(0, 256))
    return hist.astype(int).tolist()


def histogram_mean(hist_values: list[int]) -> float:
    hist = np.array(hist_values, dtype=np.float64)
    total = hist.sum()
    if total <= 0:
        return 0.0
    bins = np.arange(256, dtype=np.float64)
    return float((hist * bins).sum() / total)


def build_histogram_description(before_hist: list[int], after_hist: list[int], stage: int) -> str:
    before = np.array(before_hist, dtype=np.float64)
    after = np.array(after_hist, dtype=np.float64)
    total = max(1.0, before.sum())
    mean_before = histogram_mean(before_hist)
    mean_after = histogram_mean(after_hist)
    diff_ratio = float(np.abs(before - after).sum() / total)
    mean_delta = abs(mean_after - mean_before)

    if diff_ratio < 0.08 and mean_delta < 3:
        return (
            "Linia niebieska (oryginal) i czerwona (po przeksztalceniu) maja bardzo podobny przebieg, "
            "co oznacza, ze rozklad jasnosci pikseli praktycznie sie nie zmienil. "
            f"Srednia jasnosc pozostaje zblizona: {mean_before:.1f} -> {mean_after:.1f}. "
            f"Wskazuje to na permutacje pikseli (Etap {stage}), gdzie zmienia sie glownie ich polozenie."
        )

    if diff_ratio < 0.18 and mean_delta < 8:
        return (
            "Linia czerwona pozostaje dosc bliska linii niebieskiej, ale widac juz umiarkowane odchylenia "
            "w rozkladzie jasnosci. "
            f"Srednia jasnosc zmienia sie z {mean_before:.1f} do {mean_after:.1f}, "
            "wiec algorytm ingeruje glownie w uklad pikseli, ale zaczyna tez lekko naruszac ich wartosci."
        )

    return (
        "Linia czerwona (po przeksztalceniu) rozni sie wyraznie od linii niebieskiej (oryginal), "
        "co oznacza zmiane wartosci pikseli. "
        f"Rozklad jasnosci zostal zmodyfikowany, a srednia jasnosc przesuwa sie z {mean_before:.1f} do {mean_after:.1f}. "
        f"Wskazuje to na zastosowanie substytucji, a nie tylko przestawienia pikseli (Etap {stage})."
    )


def render_histogram_image(before: list[int], after: list[int]) -> str:
    width, height = 760, 320
    chart_x, chart_y = 44, 28
    chart_width, chart_height = width - 72, height - 62
    max_value = max(1, max(before), max(after))

    image = Image.new("RGB", (width, height), "#fffaf3")
    draw = ImageDraw.Draw(image)

    draw.line((chart_x, chart_y, chart_x, chart_y + chart_height), fill="#d4af37", width=2)
    draw.line((chart_x, chart_y + chart_height, chart_x + chart_width, chart_y + chart_height), fill="#d4af37", width=2)

    for index in range(5):
        y = chart_y + chart_height - (chart_height / 4) * index
        value = round((max_value / 4) * index)
        draw.line((chart_x, y, chart_x + chart_width, y), fill="#efe2bf", width=1)
        draw.text((8, y - 8), str(value), fill="#7f6a49")

    for index in range(5):
        x = chart_x + (chart_width / 4) * index
        value = round((255 / 4) * index)
        draw.text((x - 8, chart_y + chart_height + 8), str(value), fill="#7f6a49")

    def line_points(values: list[int]) -> list[tuple[float, float]]:
        points: list[tuple[float, float]] = []
        for index, value in enumerate(values):
            x = chart_x + (index / 255) * chart_width
            y = chart_y + chart_height - (value / max_value) * chart_height
            points.append((x, y))
        return points

    draw.line(line_points(before), fill="#5a9cf4", width=3)
    draw.line(line_points(after), fill="#de6676", width=3)
    draw.text((chart_x + 8, 10), "before", fill="#5a9cf4")
    draw.text((chart_x + 78, 10), "after", fill="#de6676")

    return array_to_data_url(np.array(image, dtype=np.uint8))


def entropy_value(image: np.ndarray) -> float:
    hist = np.array(histogram(image), dtype=np.float64)
    probs = hist / max(1.0, hist.sum())
    probs = probs[probs > 0]
    return float(-(probs * np.log2(probs)).sum())


def image_difference(a: np.ndarray, b: np.ndarray) -> dict[str, float]:
    ensure_same_shape(a, b)
    delta = np.abs(a.astype(np.int16) - b.astype(np.int16))
    changed_pixels = np.any(delta > 0, axis=2)
    return {
        "mean_abs_diff": float(delta.mean()),
        "max_diff": float(delta.max()),
        "changed_ratio": float(changed_pixels.mean()),
    }


def analyze_pair(original: np.ndarray, transformed: np.ndarray) -> dict[str, object]:
    corr_original = pixel_correlation_metrics(original)
    corr_transformed = pixel_correlation_metrics(transformed)
    diff = image_difference(original, transformed)
    hist_before = histogram(original)
    hist_after = histogram(transformed)
    return {
        "correlation_before": corr_original,
        "correlation_after": corr_transformed,
        "histogram_before": hist_before,
        "histogram_after": hist_after,
        "histogram_image": render_histogram_image(hist_before, hist_after),
        "entropy_before": entropy_value(original),
        "entropy_after": entropy_value(transformed),
        "difference": diff,
    }


def build_animation_progress_marks(frame_count: int = 21) -> list[int]:
    if frame_count <= 1:
        return [0]
    return [int(round(index * 100 / (frame_count - 1))) for index in range(frame_count)]


def build_animation_frames(
    original: np.ndarray,
    stage: int,
    key: int,
    strength: int,
    frame_count: int = 21,
) -> list[str]:
    target = apply_stage(original, stage, key, strength)
    frames = []
    marks = build_animation_progress_marks(frame_count)
    for percent in marks:
        progress = percent / 100
        if stage == 1:
            frame = apply_stage_progress(original, stage, key, strength, progress)
        else:
            frame = directional_blend(original, target, progress)
        frames.append(array_to_jpeg_data_url(frame))
    return frames


def build_algorithm_steps(
    original: np.ndarray,
    stage: int,
    key: int,
    strength: int,
) -> list[dict[str, object]]:
    steps: list[dict[str, object]] = []

    if stage == 1:
        for percent in range(0, 101):
            progress = percent / 100.0
            frame = apply_stage_progress(original, stage, key, strength, progress)
            steps.append(
                {
                    "number": percent,
                    "title": f"Przesuwanie wierszy - {percent}%",
                    "description": "Wiersze sa stopniowo przesuwane zgodnie z mapa wyznaczona przez klucz.",
                    "image": array_to_jpeg_data_url(frame),
                }
            )
        return steps

    height, width, channels = original.shape
    flat_original = original.reshape(height * width, channels)
    total = height * width
    permutation = build_permutation(total, key, 2)

    if stage == 2:
        working = flat_original.copy()
        previous_count = 0

        for percent in range(0, 101):
            current_count = int(round(total * (percent / 100.0)))
            current_count = max(0, min(total, current_count))
            if current_count > previous_count:
                working[previous_count:current_count] = flat_original[permutation[previous_count:current_count]]
                previous_count = current_count

            steps.append(
                {
                    "number": percent,
                    "title": f"Permutacja pikseli - {percent}%",
                    "description": "Piksele sa stopniowo przestawiane wedlug odwracalnej permutacji sterowanej kluczem.",
                    "image": array_to_jpeg_data_url(working.reshape(height, width, channels)),
                }
            )
        return steps

    permuted = flat_original[permutation].copy()
    working = flat_original.copy()
    previous_perm_count = 0
    previous_sub_count = 0

    for percent in range(0, 101):
        if percent <= 50:
            current_perm_count = int(round(total * ((percent / 50.0) if percent else 0.0)))
            current_perm_count = max(0, min(total, current_perm_count))
            if current_perm_count > previous_perm_count:
                working[previous_perm_count:current_perm_count] = permuted[previous_perm_count:current_perm_count]
                previous_perm_count = current_perm_count
            description = "Narasta efekt permutacji sterowanej kluczem."
        else:
            if previous_perm_count < total:
                working[:] = permuted
                previous_perm_count = total
            current_sub_count = 0
            current_sub_count = int(round(total * ((percent - 50) / 50.0)))
            current_sub_count = max(0, min(total, current_sub_count))
            if current_sub_count > previous_sub_count:
                substituted_chunk = ((permuted[previous_sub_count:current_sub_count].astype(np.uint16) + key) % 256).astype(np.uint8)
                working[previous_sub_count:current_sub_count] = substituted_chunk
                previous_sub_count = current_sub_count
            description = "Po permutacji narasta tez zmiana wartosci pikseli przez substytucje modulo 256."

        steps.append(
            {
                "number": percent,
                "title": f"Permutacja + substytucja - {percent}%",
                "description": description,
                "image": array_to_jpeg_data_url(working.reshape(height, width, channels)),
            }
        )

    return steps


def stage_summary(original: np.ndarray, stage: int, key: int, strength: int) -> dict[str, object]:
    transformed = apply_stage(original, stage, key, strength)
    pair = analyze_pair(original, transformed)
    return {
        "stage": stage,
        "label": f"Etap {stage}",
        "mean_abs_diff": pair["difference"]["mean_abs_diff"],
        "changed_ratio": pair["difference"]["changed_ratio"],
        "horizontal_corr": pair["correlation_after"]["horizontal"],
        "vertical_corr": pair["correlation_after"]["vertical"],
        "entropy": pair["entropy_after"],
    }


def compare_stages(original: np.ndarray, key: int, strength: int) -> list[dict[str, object]]:
    return [stage_summary(original, stage, key, strength) for stage in (1, 2, 3)]


def build_main_conclusions(
    original: np.ndarray,
    transformed: np.ndarray,
    restored: np.ndarray,
    stage: int,
    key: int,
    strength: int,
) -> dict[str, str]:
    correct_restore = image_difference(original, restored)
    neighbor_transformed = apply_stage(original, stage, (key + 1) % 256, strength)
    neighbor_effect = image_difference(transformed, neighbor_transformed)

    avalanche = (
        "Widac silna zmiane wizualna po zmianie klucza o 1, ale to nie jest klasyczny efekt lawinowy "
        "znany z kryptografii, bo zaleznosci sa lokalne i przewidywalne."
        if neighbor_effect["changed_ratio"] > 0.65
        else "Zmiana klucza wplywa na obraz, ale nie daje pelnego efektu lawinowego. Czesc zaleznosci pozostaje widoczna."
    )

    if stage == 1:
        why_not_cipher = (
            "Etap 1 jedynie przesuwa wiersze, wiec struktury obrazu sa nadal czytelne. To chaos wizualny, nie bezpieczenstwo."
        )
    elif stage == 2:
        why_not_cipher = (
            "Etap 2 zmienia polozenie pikseli, ale nie zmienia ich wartosci. Histogram pozostaje prawie taki sam, wiec przeciek informacji jest duzy."
        )
    else:
        why_not_cipher = (
            "Etap 3 dodaje prosta substytucje modulo 256, ale nadal jest to odwracalna, edukacyjna transformacja bez wlasciwosci nowoczesnego szyfru."
        )

    recovery = (
        "Poprawny klucz odtwarza obraz praktycznie idealnie."
        if correct_restore["changed_ratio"] == 0
        else "Odtwarzanie jest bardzo bliskie oryginalowi, ale nie idealne."
    )

    return {
        "avalanche": avalanche,
        "why_not_cipher": why_not_cipher,
        "recovery": recovery,
        "wrong_key": "",
    }


def build_wrong_key_conclusion(original: np.ndarray, wrong_restored: np.ndarray) -> str:
    wrong_restore = image_difference(original, wrong_restored)
    return (
        "Bledny klucz daje silnie znieksztalcony wynik, co pokazuje role klucza w sterowaniu transformacja."
        if wrong_restore["changed_ratio"] > 0.75
        else "Bledny klucz psuje odtworzenie, ale czesc cech obrazu moze nadal byc widoczna."
    )


def get_scramble_result(original: np.ndarray, image_key: str, stage: int, key: int, strength: int) -> dict[str, object]:
    scramble_key = f"{image_key}:{stage}:{key}:{strength}"
    cached = get_cached_value(SCRAMBLE_CACHE, scramble_key)
    if cached is not None:
        return cached

    transformed = apply_stage(original, stage, key, strength)
    restored = reverse_stage(transformed, stage, key, strength)
    result = {
        "original_url": array_to_data_url(original),
        "transformed": transformed,
        "transformed_url": array_to_data_url(transformed),
        "restored": restored,
        "restored_url": array_to_data_url(restored),
    }
    set_cached_value(SCRAMBLE_CACHE, scramble_key, result)
    return result


def get_pair_analysis(original: np.ndarray, transformed: np.ndarray, analysis_key: str) -> dict[str, object]:
    cached = get_cached_value(ANALYSIS_CACHE, analysis_key)
    if cached is not None:
        return cached

    analysis = analyze_pair(original, transformed)
    set_cached_value(ANALYSIS_CACHE, analysis_key, analysis)
    return analysis


def get_animation_frames_cached(
    original: np.ndarray,
    image_key: str,
    stage: int,
    key: int,
    strength: int,
    frame_count: int,
) -> list[str]:
    animation_key = f"{image_key}:{stage}:{key}:{strength}:{frame_count}"
    cached = get_cached_value(ANIMATION_CACHE, animation_key)
    if cached is not None:
        return cached

    frames = build_animation_frames(original, stage, key, strength, frame_count)
    set_cached_value(ANIMATION_CACHE, animation_key, frames)
    return frames


def get_algorithm_steps_cached(
    original: np.ndarray,
    image_key: str,
    stage: int,
    key: int,
    strength: int,
) -> list[dict[str, object]]:
    steps_key = f"{image_key}:{stage}:{key}:{strength}:steps"
    cached = get_cached_value(STEP_CACHE, steps_key)
    if cached is not None:
        return cached

    steps = build_algorithm_steps(original, stage, key, strength)
    set_cached_value(STEP_CACHE, steps_key, steps)
    return steps


def get_stage_comparison_cached(
    original: np.ndarray,
    image_key: str,
    key: int,
    strength: int,
) -> list[dict[str, object]]:
    comparison_key = f"{image_key}:{key}:{strength}"
    cached = get_cached_value(COMPARISON_CACHE, comparison_key)
    if cached is not None:
        return cached

    comparison = compare_stages(original, key, strength)
    set_cached_value(COMPARISON_CACHE, comparison_key, comparison)
    return comparison


def demo_image() -> np.ndarray:
    width, height = 640, 420
    image = Image.new("RGB", (width, height), "#08111f")
    draw = ImageDraw.Draw(image)

    for y in range(height):
        blend = y / max(1, height - 1)
        r = int(12 + 40 * blend)
        g = int(18 + 22 * blend)
        b = int(36 + 70 * blend)
        draw.line((0, y, width, y), fill=(r, g, b))

    for index in range(120):
        x = int((index * 53) % width)
        y = int((index * 97) % height)
        radius = 2 + (index % 5)
        color = (255, 230 - index % 40, 150 + index % 60)
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

    draw.ellipse((60, 70, 300, 310), outline=(255, 215, 140), width=5)
    draw.ellipse((95, 105, 265, 275), fill=(247, 200, 108))
    draw.polygon([(360, 95), (560, 190), (380, 320)], fill=(123, 166, 255), outline=(245, 225, 170))
    draw.rounded_rectangle((340, 250, 585, 370), radius=28, outline=(255, 216, 125), width=4)
    draw.text((365, 283), "Chaos Demo", fill=(255, 235, 180))

    glow = image.filter(ImageFilter.GaussianBlur(radius=2.5))
    image = Image.blend(glow, image, 0.78)
    return np.array(image, dtype=np.uint8)


def parse_request_image(name: str) -> np.ndarray:
    payload = request.json or {}
    data_url = payload.get(name)
    if not data_url:
        raise ValueError(f"Brakuje obrazu: {name}")
    return resize_image_if_needed(data_url_to_array(data_url))


@app.route("/")
def index():
    return render_template("index.html")


@app.post("/api/demo")
def api_demo():
    image = demo_image()
    return jsonify(
        {
            "image": array_to_data_url(image),
            "name": "magic-demo.png",
            "message": "Zaladowano demonstracyjny obraz testowy.",
        }
    )


@app.post("/api/process")
def api_process():
    started_at = time.perf_counter()
    payload = request.json or {}
    original = parse_request_image("original")
    stage = int(payload.get("stage", 1))
    key = int(payload.get("key", 64)) % 256
    strength = int(payload.get("strength", 40))
    include_comparison = bool(payload.get("include_comparison", True))
    include_animation = bool(payload.get("include_animation", True))
    include_visual_frames = bool(payload.get("include_visual_frames", False))
    include_histogram = bool(payload.get("include_histogram", True))
    include_analysis = bool(payload.get("include_analysis", True))
    frame_count = max(5, min(41, int(payload.get("frame_count", 21))))

    image_key = cache_key_for_image(original)
    process_key = (
        f"{image_key}:{stage}:{key}:{strength}:"
        f"{int(include_comparison)}:{int(include_animation)}:{int(include_histogram)}:{int(include_analysis)}:{frame_count}"
    )
    cached = get_from_cache(process_key)
    if cached is not None:
        cached_with_time = dict(cached)
        cached_with_time["processing_time_ms"] = round((time.perf_counter() - started_at) * 1000, 2)
        return jsonify(cached_with_time)

    scramble_result = get_scramble_result(original, image_key, stage, key, strength)
    transformed = scramble_result["transformed"]
    restored = scramble_result["restored"]
    analysis_key = f"{image_key}:{stage}:{key}:{strength}:analysis"
    analysis = (
        get_pair_analysis(original, transformed, analysis_key)
        if include_analysis or include_histogram
        else None
    )
    animation_progress = build_animation_progress_marks(frame_count) if include_animation else []
    animation_frames = (
        get_animation_frames_cached(original, image_key, stage, key, strength, frame_count)
        if include_animation and include_visual_frames
        else []
    )
    algorithm_steps = (
        get_algorithm_steps_cached(original, image_key, stage, key, strength)
        if include_animation
        else []
    )

    response = {
        "stage": stage,
        "key": key,
        "strength": strength,
        "original": scramble_result["original_url"],
        "transformed": scramble_result["transformed_url"],
        "restored": scramble_result["restored_url"],
        "animation_frames": animation_frames,
        "animation_progress": animation_progress,
        "steps": algorithm_steps,
        "algorithm_steps": algorithm_steps,
        "image_size": {
            "width": int(original.shape[1]),
            "height": int(original.shape[0]),
        },
        "analysis": analysis or {},
        "histogram": analysis["histogram_image"] if (analysis and include_histogram) else "",
        "histogram_description": (
            build_histogram_description(
                analysis["histogram_before"],
                analysis["histogram_after"],
                stage,
            )
            if analysis
            else ""
        ),
        "comparison": get_stage_comparison_cached(original, image_key, key, strength) if include_comparison else [],
        "conclusions": build_main_conclusions(original, transformed, restored, stage, key, strength),
        "analysis_included": include_analysis,
        "histogram_included": include_histogram and analysis is not None,
        "animation_included": include_animation,
        "comparison_included": include_comparison,
        "processing_time_ms": round((time.perf_counter() - started_at) * 1000, 2),
    }
    set_in_cache(process_key, response)
    return jsonify(response)


@app.post("/api/unscramble")
def api_unscramble():
    payload = request.json or {}
    original = parse_request_image("original")
    transformed = parse_request_image("transformed")
    stage = int(payload.get("stage", 1))
    key = int(payload.get("key", 64)) % 256
    strength = int(payload.get("strength", 40))
    original_key = cache_key_for_image(original)
    transformed_key = cache_key_for_image(transformed)
    response_key = f"{original_key}:{transformed_key}:{stage}:{key}:{strength}:unscramble"
    cached = get_cached_value(UNSCRAMBLE_CACHE, response_key)
    if cached is not None:
        return jsonify(cached)

    restored = reverse_stage(transformed, stage, key, strength)
    response = {
        "restored": array_to_data_url(restored),
        "restore_diff": image_difference(original, restored),
        "conclusions": {
            "recovery": build_main_conclusions(
                original,
                transformed,
                restored,
                stage,
                key,
                strength,
            )["recovery"]
        },
    }
    set_cached_value(UNSCRAMBLE_CACHE, response_key, response)
    return jsonify(response)


@app.post("/api/comparison")
def api_comparison():
    payload = request.json or {}
    original = parse_request_image("original")
    key = int(payload.get("key", 64)) % 256
    strength = int(payload.get("strength", 40))
    image_key = cache_key_for_image(original)
    return jsonify({"comparison": get_stage_comparison_cached(original, image_key, key, strength)})


@app.post("/api/steps")
def api_steps():
    payload = request.json or {}
    original = parse_request_image("original")
    stage = int(payload.get("stage", 1))
    key = int(payload.get("key", 64)) % 256
    strength = int(payload.get("strength", 40))
    image_key = cache_key_for_image(original)
    steps = get_algorithm_steps_cached(original, image_key, stage, key, strength)
    return jsonify(
        {
            "stage": stage,
            "key": key,
            "strength": strength,
            "steps": steps,
            "algorithm_steps": steps,
        }
    )


@app.post("/api/wrong-key")
def api_wrong_key():
    payload = request.json or {}
    original = parse_request_image("original")
    transformed = parse_request_image("transformed")
    stage = int(payload.get("stage", 1))
    key = int(payload.get("key", 64)) % 256
    strength = int(payload.get("strength", 40))
    original_key = cache_key_for_image(original)
    transformed_key = cache_key_for_image(transformed)
    response_key = f"{original_key}:{transformed_key}:{stage}:{key}:{strength}:wrong"
    cached = get_cached_value(WRONG_KEY_CACHE, response_key)
    if cached is not None:
        return jsonify(cached)

    wrong_key = (key + 17) % 256
    restored = reverse_stage(transformed, stage, wrong_key, strength)
    restore_diff = image_difference(original, restored)
    description = "Mala zmiana klucza powoduje duze roznice w obrazie."
    response = {
        "restored": array_to_data_url(restored),
        "wrong_data": array_to_data_url(restored),
        "wrong_key": wrong_key,
        "restore_diff": restore_diff,
        "metrics": {
            "mean_abs_diff": restore_diff["mean_abs_diff"],
            "max_diff": restore_diff["max_diff"],
            "non_zero_ratio": restore_diff["changed_ratio"],
        },
        "difference_lines": [description],
        "description": description,
        "conclusions": {
            "wrong_key": build_wrong_key_conclusion(original, restored)
        },
    }
    set_cached_value(WRONG_KEY_CACHE, response_key, response)
    return jsonify(response)


@app.post("/api/save")
def api_save():
    payload = request.json or {}
    transformed = parse_request_image("transformed")
    restored = parse_request_image("restored")
    saved = {
        "transformed": save_named_image(transformed, "transformed"),
        "restored": save_named_image(restored, "restored"),
    }
    return jsonify({"saved": saved})


@app.errorhandler(Exception)
def handle_error(error: Exception):
    message = str(error) or "Wystapil nieoczekiwany blad."
    return jsonify({"error": message}), 400


if __name__ == "__main__":
    app.run(debug=True)
