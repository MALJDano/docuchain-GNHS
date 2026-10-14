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

_processor = None
_model = None
_loaded_model_name = None

# Maps the field names used in regions_*.json to the cleanup rule that
# suits them. Used to auto-select cleanup from a crop's filename.
FIELD_CLEANUP_TYPES = {
    "general_average": "numeric",
    "lrn": "numeric",
    "school_year": "year",
    "student_name": "text",
    "division": "text",
    "district": "text",
}


def load_model(model_name: str = "microsoft/trocr-base-handwritten"):
    """
    Load TrOCR processor + model once and cache in module-level globals,
    so repeated calls to run_hwr() in a batch don't reload the model
    every time (that would be extremely slow). Re-loads if a DIFFERENT
    model_name is requested than what's currently cached (e.g. switching
    between the base model and a fine-tuned checkpoint in the same run).
    """
    global _processor, _model, _loaded_model_name
    if _model is None or _loaded_model_name != model_name:
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        print(f"Loading {model_name} (first run of a HF model name downloads ~1.3GB, cached after)...")
        _processor = TrOCRProcessor.from_pretrained(model_name)
        _model = VisionEncoderDecoderModel.from_pretrained(model_name)
        _loaded_model_name = model_name
        print("Model loaded.")
    return _processor, _model


def preprocess_handwritten(roi: np.ndarray, denoise: bool = True,
                            contrast: bool = True, pad: bool = True,
                            min_height: int = 96) -> np.ndarray:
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
        img = cv2.fastNlMeansDenoisingColored(img, h=7, hColor=7)

    if contrast:
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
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
         ("age 82 ." from "General Average", "ame . ZABANAL" from "Name")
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
                    ("82." -> "82", "108245000154" unchanged)
        "year"    - keep digits and dashes, normalize separators
                    ("2015- 2016" -> "2015-2016")
        "text"    - strip leading printed-label fragments and stray
                    punctuation ("ame . ZABANAL , PEARLY" -> "ZABANAL, PEARLY")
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
        return kept

    if field_type == "year":
        kept = "".join(ch for ch in text if ch.isdigit() or ch in "-–—/ ")
        kept = kept.replace("–", "-").replace("—", "-").replace("/", "-")
        kept = " ".join(kept.split())          # collapse whitespace
        kept = kept.replace(" - ", "-").replace("- ", "-").replace(" -", "-")
        return kept.strip(" -")

    if field_type == "text":
        # Drop known printed-label fragments that bleed in from the left
        # of the crop. Only stripped when followed by a separator or
        # end-of-string, so a real name STARTING with these letters
        # (e.g. "MENDOZA" vs the fragment "me") is never damaged.
        # Very short fragments like "me" are deliberately NOT included -
        # the risk of eating a real surname outweighs the tidiness.
        label_fragments = [
            "i. name", "l. name", "lrn no", "name", "ame",
            "division", "district", "school", "school year", "year",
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
                # "ame . ZABANAL" strips but "AMELIA SANTOS" does not.
                if rest == "" or rest[0] in separators:
                    text = rest.lstrip(separators)
                    stripped_any = True
                    break
            if not stripped_any:
                break

        # Tidy spacing around commas: "ZABANAL , PEARLY" -> "ZABANAL, PEARLY"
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


def run_hwr(roi_bgr: np.ndarray, model_name: str = "microsoft/trocr-base-handwritten",
             field_type: str = None, constrain_numeric: bool = False,
             num_beams: int = None, max_new_tokens: int = 24) -> dict:
    """
    Run TrOCR on a handwritten ROI (BGR OpenCV array in, text out).

    field_type controls output cleanup (see clean_output):
        "numeric" - digits/decimal only (general_average, lrn)
        "text"    - strips printed-label fragments (student_name)
        "year"    - school year ranges like 2015-2016
        None      - no cleanup, raw model output

    Returns {"value": cleaned, "raw": model output, "confidence": None}.
    The raw output is always preserved so you can see what the model
    actually produced vs. what cleanup did to it - important when
    debugging, and when reporting accuracy honestly.

    Note: unlike Tesseract's image_to_data, TrOCR's default generate()
    doesn't give an easy per-token confidence score. We report
    confidence: None here rather than fabricate one. If you need
    confidence scores, use model.generate(..., output_scores=True,
    return_dict_in_generate=True) and derive a sequence score from
    the returned logits - left out here to keep this a minimal
    working version you can extend.
    """
    processor, model = load_model(model_name)

    processed = preprocess_handwritten(roi_bgr)
    rgb = cv2.cvtColor(processed, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)

    pixel_values = processor(images=pil_img, return_tensors="pt").pixel_values

    gen_kwargs = {"max_new_tokens": max_new_tokens}
    if num_beams:
        gen_kwargs["num_beams"] = num_beams

    if constrain_numeric:
        key = (model_name, NUMERIC_CHARSET)
        if key not in _ALLOWED_CACHE:
            _ALLOWED_CACHE[key] = _allowed_token_ids(processor, NUMERIC_CHARSET)
        allowed = _ALLOWED_CACHE[key]
        # prefix_allowed_tokens_fn is applied at every decoding step, so
        # the model can only ever emit digits, '.', '-', space, or a
        # special token.
        gen_kwargs["prefix_allowed_tokens_fn"] = lambda batch_id, input_ids: allowed

    generated_ids = model.generate(pixel_values, **gen_kwargs)
    text = processor.batch_decode(generated_ids, skip_special_tokens=True)[0]
    raw = text.strip()

    return {
        "value": clean_output(raw, field_type=field_type),
        "raw": raw,
        "confidence": None,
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
