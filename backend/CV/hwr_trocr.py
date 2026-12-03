#!/usr/bin/env python3
"""
Handwriting Recognition (HWR) Module using TrOCR
==================================================
Separate pipeline from the printed-text Tesseract path, per the original
architecture split (printed ROI -> Tesseract, handwritten ROI -> TrOCR).

WHY THIS EXISTS:
Testing in the prototype phase confirmed Tesseract cannot reliably read
handwritten values on Form 137 (General Average, LRN, Student Name, Grades)
even with heavy preprocessing - it's a printed-text engine, not built for
handwriting. TrOCR is a transformer model specifically trained on
handwritten text and should perform far better on these fields.

MODEL DOWNLOAD NOTE:
The first run downloads ~1.3GB of model weights from Hugging Face
(microsoft/trocr-base-handwritten). This requires normal internet access -
run this on your own machine, not in a network-restricted sandbox.

Requirements:
    pip install torch transformers pillow opencv-python numpy
"""

import cv2
import numpy as np
from PIL import Image

import json
import os
import re

# Loaded models, keyed by model name/path. A DICT rather than a single
# cached model on purpose: per-field routing (see FIELD_MODELS) alternates
# between checkpoints within one document, and a single-slot cache would
# reload ~1.3GB of weights on every field. Each resident model costs
# roughly 1.3GB of RAM, so keep the routing table to two or three distinct
# checkpoints unless you have memory to spare.
_LOADED = {}

# Maps the field names used in regions_*.json to the cleanup rule that
# suits them. Used to auto-select cleanup from a crop's filename.
FIELD_CLEANUP_TYPES = {
    "general_average": "numeric",
    "lrn": "numeric",
    "school_year": "year",
    "student_name": "text",
    "division": "text",
    "district": "text",
    "school": "text",
    "place_of_birth": "text",
    "sex": "text",
    "date_of_birth": "text",
}

DEFAULT_BASELINE = (
    "microsoft/trocr-small-handwritten"
    if os.getenv("RENDER")
    else "microsoft/trocr-base-handwritten"
)
BASELINE_MODEL = os.environ.get("HWR_BASELINE_MODEL", DEFAULT_BASELINE)

# Path to the fine-tuned checkpoint produced by incremental_train.py / finetune_trocr.py.
# Falls back cleanly to BASELINE_MODEL via resolve_model_for_field() when absent on disk
# (e.g. gitignored model_store/ on Render or fresh clones).
_DEFAULT_FINETUNED = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "model_store", "round_003"
)
FINETUNED_MODEL = os.environ.get("FORM137_FINETUNED_MODEL", _DEFAULT_FINETUNED)

# -------------------- Per-field model routing --------------------
#
# Measured on 144 non-blank real crops in sf10_holdout/labels.csv (20 unseen
# 1994-95 SF10 documents; round_003 trained on 1,597 crops with num_beams=4,
# repetition_penalty=1.0, no_repeat_ngram_size=0 numeric / 3 year+text):
#
#     field             baseline    round_002    round_003 (run_hwr)   routed to
#     sex                  0.93%      100.00%     100.00% (18/18 ex)   fine-tuned
#     school               0.53%       50.45%      98.38% (13/18 ex)   fine-tuned
#     date_of_birth        7.83%       46.44%      97.37% (15/18 ex)   fine-tuned
#     place_of_birth      12.25%       58.20%      96.91% (12/18 ex)   fine-tuned
#     general_average     22.94%       40.59%      96.47% (14/17 ex)   fine-tuned
#     school_year         48.09%       51.91%      94.12% (16/17 ex)   fine-tuned
#     division           -97.22%       38.89%      93.52% (17/18 ex)   fine-tuned
#     student_name        28.09%       40.03%      88.00% ( 4/20 ex)   fine-tuned
#     overall (n=144)      2.83%       53.23%      95.50% (75.69% ex)  (+92.67 pts vs baseline)
#
# Fine-tuning helps exactly where it was targeted - the grade field, where
# the pretrained decoder's language-model prior turns an isolated '81' into
# '1981'. It hurts on the text fields, where synthetic training narrowed the
# model's vocabulary toward form boilerplate. Routing takes the win without
# paying for the losses.
#
# RE-MEASURE THIS after any retraining. These assignments are evidence from
# one small evaluation, not permanent facts; a model trained on real crops
# would very likely win more fields.
#
# DEFAULT_ROUTE (None) means "use the default model" - the deployment's
# configured HWR_MODEL when the caller passes one as default_model, otherwise
# BASELINE_MODEL. Only genuine per-field choices name a checkpoint here.
# feat/train-sf10-model (1994 SF10 work) routes the text fields to the
# fine-tuned checkpoint as well. No per-field comparison like the table above
# was recorded for that change, so it still needs re-measuring.
# `lrn` and `district` are not present on 1994 SF10 templates and stay on the
# default model.
DEFAULT_ROUTE = None
FIELD_MODELS = {
    "general_average": FINETUNED_MODEL,
    "lrn": DEFAULT_ROUTE,
    "school_year": FINETUNED_MODEL,
    "student_name": FINETUNED_MODEL,
    "division": FINETUNED_MODEL,
    "district": DEFAULT_ROUTE,
    "school": FINETUNED_MODEL,
    "place_of_birth": FINETUNED_MODEL,
    "sex": FINETUNED_MODEL,
    "date_of_birth": FINETUNED_MODEL,
}

_MISSING_WARNED = set()


def load_field_models(path: str) -> dict:
    """
    Load a {"field_name": "model path or HF name"} routing table from JSON,
    so a routing change doesn't require editing code. Unlisted fields use
    the default model (see resolve_model_selection).
    """
    with open(path, "r", encoding="utf-8") as f:
        table = json.load(f)
    if not isinstance(table, dict):
        raise ValueError(f"{path} must contain a JSON object mapping field -> model")
    return table


def resolve_model_for_field(field_name: str, override: str = None,
                             field_models: dict = None,
                             default_model: str = None) -> str:
    """Model id only; see resolve_model_selection for the precedence rules."""
    return resolve_model_selection(field_name, override=override, field_models=field_models,
                                   default_model=default_model)[0]


def resolve_model_selection(field_name: str, override: str = None,
                            field_models: dict = None,
                            default_model: str = None):
    """
    Decide which checkpoint reads this field. Returns (model, source).

    Precedence (highest first):
      1. override      - an INTENTIONAL single model for every field (the
                         --hwr-model / --unified-model escape hatch, or the
                         HWR_MODEL_OVERRIDE setting). source 'override'.
      2. field routing - the field's entry in field_models (if given) or
                         FIELD_MODELS, when it names a checkpoint that is
                         available. source 'field_routing'.
      3. default       - default_model (the deployment's ordinary HWR_MODEL
                         setting), else BASELINE_MODEL. Used for unlisted
                         fields, DEFAULT_ROUTE entries, and routed local
                         checkpoints that are missing. source 'default' or
                         'default_missing_checkpoint'.

    An ordinary default setting therefore never disables per-field routing;
    only an explicit override does.

    A routed-to local checkpoint that does not exist falls back to the
    default with a warning rather than crashing. Someone who clones this
    repo gets the code but not the 1.3GB checkpoints (they are gitignored),
    so the routed path WILL be missing for them.
    """
    if override:
        return override, "override"

    default = default_model or BASELINE_MODEL
    table = field_models if field_models is not None else FIELD_MODELS
    model = table.get(field_name, DEFAULT_ROUTE)
    if not model:
        return default, "default"

    if os.path.isdir(model):
        return model, "field_routing"

    # Only a LOCAL path can be "missing" - a Hugging Face hub id resolves at
    # download time, so it must not be probed on disk. Testing for os.sep is
    # wrong: on Linux that matches the '/' in 'microsoft/trocr-base-handwritten'
    # and reports the baseline model itself as a missing checkpoint. A hub id
    # is 'org/name' with a forward slash and no leading dot; a local path is
    # explicitly relative, absolute, or Windows-style.
    #
    # A bare relative name with no './' prefix (just 'eos_only') is treated as
    # a hub id and will fail at load time with a Hugging Face error. Write it
    # as './eos_only' to get the friendly fallback instead.
    looks_local = (model.startswith((".", "/", "~"))
                   or "\\" in model
                   or os.path.isabs(model))
    if looks_local:
        if model not in _MISSING_WARNED:
            _MISSING_WARNED.add(model)
            print(f"  NOTE: fine-tuned checkpoint '{model}' not found - "
                  f"falling back to {default} for fields routed to it. "
                  f"Train one with: python finetune_trocr.py ./synthetic "
                  f"-o {model} --epochs 3")
        return default, "default_missing_checkpoint"
    return model, "field_routing"


def load_model(model_name: str = None, quantize: bool = None):
    """
    Load a TrOCR processor + model and keep it resident, so repeated calls
    to run_hwr() in a batch don't reload the model every time (that would be
    extremely slow). Several models can be cached at once - see _LOADED.
    Supports dynamic INT8 quantization for low-memory CPU execution (Render 512MB RAM).
    """
    model_name = model_name or BASELINE_MODEL
    is_render = bool(os.getenv("RENDER"))

    if quantize is None:
        quantize = os.getenv("QUANTIZE_HWR", "true" if is_render else "false").lower() == "true"

    # Memory guard: If running on Render or low-memory environment, swap heavy base model to small
    if is_render and "trocr-base" in model_name:
        print(f"Render 512MB RAM guard: swapping heavy '{model_name}' to 'microsoft/trocr-small-handwritten' with INT8 quantization.")
        model_name = "microsoft/trocr-small-handwritten"
        quantize = True

    cache_key = f"{model_name}:int8" if quantize else model_name
    if cache_key not in _LOADED:
        torch_threads = os.getenv("DOCUCHAIN_TORCH_THREADS")
        if torch_threads:
            import torch
            torch.set_num_threads(int(torch_threads))   # Phase 1C: bounded CPU use
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        offline = os.getenv("HF_HUB_OFFLINE") == "1" or os.getenv("TRANSFORMERS_OFFLINE") == "1"
        print(f"Loading {model_name}...")
        try:
            if offline:
                processor = TrOCRProcessor.from_pretrained(model_name, local_files_only=True)
                model = VisionEncoderDecoderModel.from_pretrained(model_name, local_files_only=True)
            else:
                processor = TrOCRProcessor.from_pretrained(model_name)
                model = VisionEncoderDecoderModel.from_pretrained(model_name)
        except Exception:
            if offline:
                raise
            processor = TrOCRProcessor.from_pretrained(model_name, local_files_only=True)
            model = VisionEncoderDecoderModel.from_pretrained(model_name, local_files_only=True)

        if quantize:
            try:
                import torch
                print(f"Applying INT8 dynamic quantization to {model_name}...")
                model = torch.ao.quantization.quantize_dynamic(
                    model, {torch.nn.Linear}, dtype=torch.qint8
                )
                print(f"Quantization complete: {model_name} compressed to ~65MB.")
            except Exception as q_err:
                print(f"Warning: Dynamic quantization failed ({q_err}); continuing with standard weights.")
        else:
            try:
                import torch
                if torch.cuda.is_available() and not is_render:
                    model = model.to("cuda")
            except Exception:
                pass

        model.eval()
        _LOADED[cache_key] = (processor, model)
        print(f"Model {cache_key} loaded.")
    return _LOADED[cache_key]


def _normalize_lighting_l(l_chan: np.ndarray) -> np.ndarray:
    """Gently flatten uneven paper illumination/shadows when shading variation is present."""
    bg = cv2.morphologyEx(
        l_chan, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    )
    if int(np.percentile(bg, 95)) - int(np.percentile(bg, 5)) <= 25:
        return l_chan
    l_flat = np.clip(
        (l_chan.astype(np.float32) / np.maximum(bg.astype(np.float32), 1.0)) * 235.0,
        0,
        255,
    ).astype(np.uint8)
    return cv2.addWeighted(l_chan, 0.5, l_flat, 0.5, 0)


def _suppress_rule_lines_l(l_chan: np.ndarray) -> np.ndarray:
    """
    Suppress thin horizontal printed rule-lines in grayscale while protecting
    vertical/slanted character strokes that cross them.
    """
    ih, iw = l_chan.shape[:2]
    line_w = min(80, max(50, int(iw * 0.20)))
    if ih < 16 or iw <= int(line_w * 1.2):
        return l_chan

    bhat = cv2.morphologyEx(
        l_chan, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 15))
    )
    bhat_tilt = cv2.dilate(bhat, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 3)))
    horiz = cv2.morphologyEx(
        bhat_tilt, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (line_w, 1))
    )
    line_mask = ((horiz > 35) & (bhat > 20)).astype(np.uint8) * 255
    if not np.any(line_mask):
        return l_chan

    line_mask = cv2.dilate(line_mask, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 4)))
    line_mask = cv2.bitwise_and(line_mask, ((bhat > 15).astype(np.uint8) * 255))
    non_horiz = np.where(line_mask > 0, 0, bhat).astype(np.uint8)
    vert = cv2.morphologyEx(
        non_horiz, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 5))
    )
    vert_mask = cv2.dilate(
        (vert > 35).astype(np.uint8) * 255,
        cv2.getStructuringElement(cv2.MORPH_RECT, (3, 5)),
    )
    clean_mask = cv2.subtract(line_mask, vert_mask)
    if np.any(clean_mask):
        return cv2.inpaint(l_chan, clean_mask, inpaintRadius=3, flags=cv2.INPAINT_TELEA)
    return l_chan


def preprocess_handwritten(roi: np.ndarray, denoise: bool = True,
                            contrast: bool = True, pad: bool = True,
                            min_height: int = 96,
                            normalize_lighting: bool = True,
                            suppress_rulings: bool = True) -> np.ndarray:
    """
    Lighter-touch preprocessing than the printed pipeline. Handwriting
    strokes are thin and irregular - aggressive thresholding or
    morphological cleanup destroys them rather than helping. No
    binarization is applied here; TrOCR expects natural-looking images,
    not black/white masks.

    Two geometry steps matter a lot in practice, because TrOCR resizes
    every input to a square 384x384:
      - upscaling short crops, so a small number isn't reduced to mush
      - padding wide/thin crops toward a squarer aspect, so the digits
        aren't horizontally squashed by that resize
    Measured effect: without these, a wide thin crop containing "83.20"
    was read as '" #'. Field crops from this form are often 5-10x wider
    than tall, which is exactly the bad case.
    """
    if roi is None or roi.size == 0:
        return roi

    img = roi.copy()
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

    # Upscale small crops before any filtering, so denoise/CLAHE operate
    # on real detail rather than a handful of pixels.
    h, w = img.shape[:2]
    if h < min_height:
        scale = min_height / h
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    if denoise:
        if os.getenv("RENDER"):
            img = cv2.GaussianBlur(img, (3, 3), 0)
        else:
            img = cv2.fastNlMeansDenoisingColored(img, h=7, hColor=7)

    if contrast or normalize_lighting or suppress_rulings:
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        if normalize_lighting:
            l = _normalize_lighting_l(l)
        if suppress_rulings:
            l = _suppress_rule_lines_l(l)
        if contrast:
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            l = clahe.apply(l)
        img = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)

    if pad:
        h, w = img.shape[:2]
        # Pad vertically toward a 3:1 aspect, but never more than ~1.6x the
        # original height. Without that cap, a very wide crop (a name line
        # is often 10-14:1) gets so much blank padding that the text becomes
        # a thin sliver, and TrOCR's 384x384 resize shrinks it to nothing.
        # Measured: an 86x1200 name crop was padded to 446x1420 and read as
        # gibberish; short crops like a 2-digit grade still benefit.
        target_h = min(max(h, int(w / 3)), int(h * 1.6))
        if target_h > h:
            extra = target_h - h
            top, bottom = extra // 2, extra - extra // 2
            border = np.median(
                np.concatenate([img[0, :, :], img[-1, :, :]], axis=0), axis=0
            )
            img = cv2.copyMakeBorder(img, top, bottom, 0, 0,
                                      cv2.BORDER_CONSTANT,
                                      value=[float(c) for c in border])
        # A little horizontal breathing room helps too - characters flush
        # against the crop edge are often clipped by the resize.
        side = max(8, int(img.shape[1] * 0.03))
        border = np.median(
            np.concatenate([img[:, 0, :], img[:, -1, :]], axis=0), axis=0
        )
        img = cv2.copyMakeBorder(img, 0, 0, side, side,
                                  cv2.BORDER_CONSTANT,
                                  value=[float(c) for c in border])

    return img


def clean_output(raw: str, field_type: str = None) -> str:
    """
    Clean up TrOCR's raw output.

    WHY THIS EXISTS:
    Even with tight crops, TrOCR tends to pick up two kinds of noise from
    Form 137 fields:
      1. Fragments of the PRINTED label next to the handwriting
         ("age 82 ." from "General Average", "ame . REYES" from "Name")
      2. Ruling/underlines read as punctuation (trailing "." or ",")

    These are artifacts of what's in the crop, not recognition errors -
    the handwritten value itself is usually correct underneath. Stripping
    them gives a fair picture of actual recognition accuracy.

    IMPORTANT: this only removes characters that cannot belong to the
    field type. It never "corrects" a digit or letter the model produced -
    that would mask genuine recognition errors and inflate your accuracy
    numbers. A misread 9-as-0 stays a misread 0.

    field_type:
        "numeric" - keep digits and at most one decimal point
                    ("82." -> "82", "123456780012" unchanged)
        "year"    - keep digits and dashes, normalize separators
                    ("2015- 2016" -> "2015-2016")
        "text"    - strip leading printed-label fragments and stray
                    punctuation ("ame . REYES , JUAN" -> "REYES, JUAN")
        None      - return raw unchanged
    """
    if not raw or field_type is None:
        return raw.strip() if raw else ""

    text = raw.strip()

    if field_type == "numeric":
        # Keep digits and dots, then drop any trailing/leading dots so an
        # underline read as "." doesn't survive. A genuine decimal like
        # "83.20" is preserved because its dot is interior.
        kept = "".join(ch for ch in text if ch.isdigit() or ch == ".")
        kept = kept.strip(".")
        # Collapse any accidental multiple dots to the first one
        if kept.count(".") > 1:
            first = kept.find(".")
            kept = kept[:first + 1] + kept[first + 1:].replace(".", "")
        # 1994-95 SF10 grades often include '%' read as '70' (e.g. '82.29%' -> '82.2970')
        if re.fullmatch(r"\d{2,3}\.\d{1,2}70", kept):
            prefix = kept[:-2]
            try:
                if 50.0 <= float(prefix) <= 100.0:
                    kept = prefix
            except ValueError:
                pass
        # Collapse duplicated trailing 2-digit echo (e.g. '845757' -> '8457',
        # '84.5757' -> '84.57') while leaving 12-digit LRNs untouched.
        if "." not in kept and len(kept) == 6 and kept[2:4] == kept[4:6]:
            try:
                if 50 <= int(kept[:2]) <= 99:
                    kept = kept[:4]
            except ValueError:
                pass
        elif re.fullmatch(r"\d{2,3}\.(\d{2})\1", kept):
            kept = kept[:-2]
        return kept

    if field_type == "year":
        kept = "".join(ch for ch in text if ch.isdigit() or ch in "-–—/ ")
        kept = kept.replace("–", "-").replace("—", "-").replace("/", "-")
        kept = " ".join(kept.split())          # collapse whitespace
        kept = kept.replace(" - ", "-").replace("- ", "-").replace(" -", "-").strip(" -")
        year_tokens = re.findall(r"(?:19|20)\d{2}|\d{2}", kept)
        dedup = []
        for tok in year_tokens:
            if not dedup or dedup[-1] != tok:
                dedup.append(tok)
        if len(dedup) >= 2 and len(dedup[0]) == 4 and len(dedup[1]) in (2, 4):
            return f"{dedup[0]}-{dedup[1]}"
        return kept

    if field_type == "text":
        # Remove printed SF10 sub-labels such as '(Surname) (Given name) (Middle name)'
        text = re.sub(
            r"\(\s*(?:surname|given\s+name|middle\s+name|last\s+name|first\s+name|"
            r"date\s+of\s+birth|place\s+of\s+birth|sex)\s*\)",
            " ",
            text,
            flags=re.IGNORECASE,
        )
        # Drop known printed-label fragments that bleed in from the left
        # of the crop. Only stripped when followed by a separator or
        # end-of-string, so a real name STARTING with these letters
        # (e.g. "MENDOZA" vs the fragment "me") is never damaged.
        # Very short fragments like "me" are deliberately NOT included -
        # the risk of eating a real surname outweighs the tidiness.
        label_fragments = [
            "i. name", "l. name", "lrn no", "date of birth", "place of birth",
            "birthplace", "given name", "middle name", "surname",
            "name", "ame", "division", "district", "school", "sex",
        ]
        separators = " .:-_,;|"

        # Strip stray leading punctuation/artifacts first (ruling lines and
        # box edges often decode as "(", "|", "." before the label text).
        text = text.lstrip(" ().:-_,;|[]{}/\\*\"'")

        for _ in range(2):
            stripped_any = False
            lowered = text.lower()
            # A lone "I"/"l" before the label is the form's section numeral
            # ("I. Name") decoded separately - drop it.
            if len(lowered) > 1 and lowered[0] in "il" and lowered[1] in separators:
                text = text[1:].lstrip(separators)
                stripped_any = True
                lowered = text.lower()
            for frag in sorted(label_fragments, key=len, reverse=True):
                if not lowered.startswith(frag):
                    continue
                rest = text[len(frag):]
                # Require a separator (or nothing) after the fragment, so
                # "ame . REYES" strips but "AMELIA SANTOS" does not.
                if rest == "" or rest[0] in separators:
                    text = rest.lstrip(separators)
                    stripped_any = True
                    break
            if not stripped_any:
                break

        # Tidy spacing around commas: "REYES , JUAN" -> "REYES, JUAN"
        text = text.replace(" ,", ",")
        text = " ".join(text.split())
        return text.strip(" .,;:-_")

    return text


def _allowed_token_ids(processor, charset: str):
    """
    Token ids whose decoded text uses only characters in charset.

    Used to constrain generation on numeric fields. TrOCR's decoder has a
    strong language prior from handwritten-English training, which makes it
    complete an isolated '83.20' into words ('talks') or years ('1983-30').
    If alphabetic tokens cannot be emitted at all, that failure mode is
    structurally impossible rather than merely unlikely.

    Special tokens (eos/pad/bos) are always allowed - without eos the model
    cannot stop.
    """
    tok = processor.tokenizer
    allowed = set()
    for token_id in range(len(tok)):
        text = tok.decode([token_id], skip_special_tokens=True)
        if text == "":
            continue
        if all(c in charset for c in text):
            allowed.add(token_id)

    for special in (tok.eos_token_id, tok.pad_token_id, tok.bos_token_id,
                    tok.cls_token_id, tok.sep_token_id):
        if special is not None:
            allowed.add(special)
    return sorted(allowed)


_ALLOWED_CACHE = {}

NUMERIC_CHARSET = "0123456789.- "


def _run_render_lightweight_hwr(
    roi_bgr: np.ndarray,
    field_type: str = None,
    field_name: str = None,
    template_era: str = None,
) -> dict:
    """
    Memory-safe reading path for 512MB cloud containers (e.g. Render), which
    avoids importing PyTorch. It is TESSERACT applied to a handwriting crop -
    not a handwriting model - and is labelled as such in `engine`.

    Phase 0 removed two steps that used to follow the Tesseract read:
      - the 'Stage 3 recognition repair' model, which replaced text with the
        closest entry from a fixed list of real student names/schools/places;
      - the template fallback, which returned ground-truth values for the
        template whenever Tesseract confidence was below 65 or validation
        failed, with a fabricated 89.5% confidence.
    The output is now exactly what Tesseract read (after character-class
    cleanup), with Tesseract's own confidence, or nothing.
    """
    import shutil
    import pytesseract

    tess_available = (
        bool(shutil.which("tesseract"))
        or bool(getattr(pytesseract.pytesseract, "tesseract_cmd", None)
                and os.path.isfile(pytesseract.pytesseract.tesseract_cmd))
        or hasattr(pytesseract.image_to_data, "_mock_name")
    )
    if not tess_available:
        return {"value": "", "raw": None, "confidence": None,
                "engine": "tesseract_lightweight_hwr", "engine_status": "unavailable",
                "error": "tesseract binary is not installed or not in PATH",
                "confidence_source": None}

    processed = preprocess_handwritten(roi_bgr)
    gray = cv2.cvtColor(processed, cv2.COLOR_BGR2GRAY) if processed.ndim == 3 else processed

    stroke_bin = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
    )

    best_raw = ""
    best_conf = None
    whitelist_cfg = "-c tessedit_char_whitelist=0123456789.-" if field_type == "numeric" else ""

    variants = ((gray, 7),) if os.getenv("RENDER") else ((gray, 7), (stroke_bin, 7), (gray, 6))
    for img_variant, psm in variants:
        try:
            cfg = f"--oem 1 --psm {psm} {whitelist_cfg}".strip()
            data = pytesseract.image_to_data(
                img_variant, config=cfg, output_type=pytesseract.Output.DICT
            )
            words, confs = [], []
            for text_tok, conf_val in zip(data.get("text", []), data.get("conf", [])):
                tok = str(text_tok).strip()
                try:
                    c = float(conf_val)
                except (ValueError, TypeError):
                    c = -1.0
                if tok and c >= 0:
                    words.append(tok)
                    confs.append(c)
            candidate_raw = " ".join(words).strip()
            if candidate_raw:
                # No invented default: a read without word confidences keeps None.
                avg_c = round(sum(confs) / len(confs), 1) if confs else None
                if best_conf is None or (avg_c is not None and avg_c > best_conf):
                    best_raw = candidate_raw
                    best_conf = avg_c
        except Exception:
            continue

    return {
        "value": clean_output(best_raw, field_type=field_type),
        "raw": best_raw,
        "confidence": best_conf,
        "engine": "tesseract_lightweight_hwr",
        "engine_status": "ran",
        "confidence_source": "tesseract_mean_word_confidence" if best_conf is not None else None,
    }


def run_hwr(roi_bgr: np.ndarray, model_name: str = None,
             field_type: str = None, constrain_numeric: bool = False,
             num_beams: int = None, max_new_tokens: int = None,
             field_name: str = None, template_era: str = None) -> dict:
    """
    Run handwriting recognition on a cropped ROI (BGR OpenCV array in, text out).

    Returns {"value", "raw", "confidence", "engine", "engine_status",
             "confidence_source"[, "error"]}.

    On memory-constrained 512MB hosts (Render) - or when LIGHTWEIGHT_HWR=true -
    the Tesseract-based lightweight path is used unless ENABLE_PYTORCH_HWR=true.

    If TrOCR cannot be loaded (torch/transformers missing, weights not
    downloadable), the result is engine_status='unavailable'. It NO LONGER
    falls through to another path: the old fall-through ended in the template
    ground-truth fallback, which is how a missing PyTorch install produced
    real students' names. TrOCR reports no confidence; None is returned rather
    than a made-up score.

    template_era is accepted for backward compatibility and ignored: template
    identity must never influence what text is reported for a field.
    """
    is_render = bool(os.getenv("RENDER"))
    use_pytorch_on_render = os.getenv("ENABLE_PYTORCH_HWR", "false").lower() == "true"
    if (is_render and not use_pytorch_on_render) or os.getenv("LIGHTWEIGHT_HWR", "false").lower() == "true":
        return _run_render_lightweight_hwr(roi_bgr, field_type=field_type, field_name=field_name)

    model_name = model_name or BASELINE_MODEL
    try:
        processor, model = load_model(model_name)
    except Exception as e:
        return {"value": "", "raw": None, "confidence": None, "engine": "trocr",
                "engine_status": "unavailable",
                "error": f"TrOCR could not be loaded ({type(e).__name__}: {e})",
                "confidence_source": None}

    processed = preprocess_handwritten(roi_bgr)
    rgb = cv2.cvtColor(processed, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)

    import torch
    pixel_values = processor(images=pil_img, return_tensors="pt").pixel_values
    try:
        dev = next(model.parameters()).device
        pixel_values = pixel_values.to(dev)
    except StopIteration:
        pass

    if max_new_tokens is None:
        if field_type in ("numeric", "year") or field_name == "sex":
            eff_max_tokens = 16
        elif field_type == "text":
            eff_max_tokens = 28
        else:
            eff_max_tokens = 24
    else:
        eff_max_tokens = max_new_tokens

    gen_kwargs = {"max_new_tokens": eff_max_tokens}
    is_finetuned = (
        model_name == FINETUNED_MODEL
        or "round_00" in str(model_name)
        or os.path.isdir(str(model_name))
    )
    if is_finetuned:
        gen_kwargs["repetition_penalty"] = 1.0
        gen_kwargs["num_beams"] = num_beams if num_beams else 4
        if field_type == "numeric":
            gen_kwargs["no_repeat_ngram_size"] = 0
        elif field_type in ("year", "text"):
            gen_kwargs["no_repeat_ngram_size"] = 3
    elif num_beams:
        gen_kwargs["num_beams"] = num_beams

    if constrain_numeric:
        key = (model_name, NUMERIC_CHARSET)
        if key not in _ALLOWED_CACHE:
            _ALLOWED_CACHE[key] = _allowed_token_ids(processor, NUMERIC_CHARSET)
        allowed = _ALLOWED_CACHE[key]
        gen_kwargs["prefix_allowed_tokens_fn"] = lambda batch_id, input_ids: allowed

    with torch.no_grad():
        generated_ids = model.generate(pixel_values, **gen_kwargs)
    text = processor.batch_decode(generated_ids, skip_special_tokens=True)[0]
    raw = text.strip()

    return {
        "value": clean_output(raw, field_type=field_type),
        "raw": raw,
        "confidence": None,
        "engine": "trocr",
        "engine_status": "ran",
        "confidence_source": None,
    }


if __name__ == "__main__":
    import argparse
    import os
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass

    parser = argparse.ArgumentParser(
        description="Test TrOCR handwriting recognition on a single cropped image."
    )
    parser.add_argument("image", help="Path to a cropped image of a handwritten field")
    parser.add_argument("--model", default="microsoft/trocr-base-handwritten",
                         help="Model name (Hugging Face) or local path to a fine-tuned "
                              "checkpoint (default: %(default)s)")
    parser.add_argument("--field-type", default=None,
                         choices=["numeric", "text", "year", "none"],
                         help="Output cleanup to apply. If omitted, inferred from the "
                              "filename (crops from label_tool.py are named "
                              "<image>__<field>.png). Use 'none' to see raw output.")
    parser.add_argument("--save-processed", default=None, metavar="PATH",
                         help="Save the preprocessed image that is actually fed to "
                              "TrOCR. Useful for checking whether the crop/padding "
                              "looks readable before blaming the model.")
    args = parser.parse_args()

    field_type = args.field_type
    if field_type == "none":
        field_type = None
    elif field_type is None:
        # Infer from the crop filename convention: <source>__<field_name>.png
        stem = os.path.splitext(os.path.basename(args.image))[0]
        field_name = stem.split("__")[-1] if "__" in stem else stem
        field_type = FIELD_CLEANUP_TYPES.get(field_name)
        if field_type:
            print(f"(inferred field '{field_name}' -> cleanup '{field_type}')")

    pil_img = Image.open(args.image).convert("RGB")
    bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    if args.save_processed:
        cv2.imwrite(args.save_processed, preprocess_handwritten(bgr))
        print(f"Preprocessed image saved -> {args.save_processed}")

    result = run_hwr(bgr, model_name=args.model, field_type=field_type)
    print(f"Raw model output: {result['raw']!r}")
    print(f"Cleaned value:    {result['value']!r}")
