# Experiment 3 — Synthetic Data Fine-Tuning

**Result: REJECTED.** Fine-tuning on synthetic data reduced real-document
character accuracy from 44.5% to 12.5%. Not adopted.

---

## Hypothesis

TrOCR's most diagnosable failure is a language-prior bias rather than a
visual one: it reads digits correctly but completes an isolated two-digit
grade into a plausible year.

    81      ->  1981
    83.20   ->  1983-30

This survived every decoding configuration tested (Experiment 1), so it
appears to be in the model's learned representation. Training on thousands
of isolated grades labelled as grades should correct it - and that signal
does not require real documents, which were unavailable in quantity.

---

## Method

`generate_synthetic.py` renders field crops with labels decided before
rendering, so ground truth is exact by construction.

- 2,000 crops across 5 field types (grade, lrn, school_year, name, school)
- 6 open-licence handwriting fonts
- Filipino surnames and place names, to match the real distribution
- Degradation applied: ruling lines, paper texture and blotching, lighting
  gradient, rotation (±2.2°), Gaussian blur, sensor noise, contrast loss,
  JPEG artefacts
- 85/15 train/validation split

Training: `finetune_trocr.py`, from `microsoft/trocr-base-handwritten`,
on a consumer NVIDIA GPU, ~1 minute per epoch.

**Test set: the 14 verified crops from the 5 real documents.** These were
never trained on, so this is a genuine held-out evaluation.

---

## Results

| Configuration | Char accuracy | Exact match | Train loss | Eval loss |
|---|---|---|---|---|
| Baseline (no fine-tuning) | **44.5%** | **21.4%** | — | — |
| Fine-tuned, 1 epoch | 12.5% | 0.0% | 1.457 | 0.447 |
| Fine-tuned, 5 epochs | 13.3% | 7.1% | 0.714 | 0.376 |

Per field, 5-epoch model versus baseline:

| Field | Baseline exact | Fine-tuned exact |
|---|---|---|
| general_average | 33.3% | 33.3% |
| school_year | 40.0% | 0.0% |
| lrn | 0.0% | 0.0% |
| student_name | 0.0% | 0.0% |

---

## Diagnosis

Loss behaved as training should: 1.457 down to 0.714, with eval loss
(0.376) below train loss, indicating no overfitting *to the synthetic
distribution*. The model learned what it was shown. What it was shown did
not transfer.

The failure mode is specific and points at the cause:

| Truth | 1 epoch | 5 epochs |
|---|---|---|
| `82` | `828282` | `82` |
| `2015-2016` | `201520162016` | `201520162016` |
| `81` | `810102` | `81000000` |
| `83.20` | `1983203320` | `18383832020` |

**The model repeats fragments and loses structure.** It still perceives
the content - `81` appears inside `810102`, and a surname (redacted) survives as a misspelled fragment
- so the vision encoder is intact. What degraded is the decoder's sense of
where a sequence ends.

The likely cause is a framing mismatch. Synthetic crops have consistent
padding and tight, uniform margins; real crops have variable whitespace,
intruding ruling lines, and fragments of adjacent printed labels. One
epoch was sufficient to overwrite the pretrained model's stopping
behaviour with the synthetic set's regularity.

Notably the damage was **not dosage-dependent**: 1 epoch was as harmful as
5 (12.5% vs 13.3%), and 1 epoch scored 0% exact match. Reducing exposure
does not mitigate it.

---

## Conclusions

1. **Synthetic rendering does not transfer to photographed historical
   documents.** Low validation loss on synthetic data is not evidence of
   real-world capability; the two were inversely related here.

2. **The bottleneck is genuinely real labelled data**, not a shortage of
   training volume. 2,000 synthetic examples were worse than none.

3. **Fine-tuning can degrade a pretrained model quickly.** A single epoch
   on mismatched data cost more than half the baseline accuracy. Any
   future fine-tuning must be evaluated against a held-out real test set
   before adoption, not assumed beneficial because loss fell.

---

## What was retained

- `finetune_trocr.py` is now verified working end to end - previously
  untested. Training runs at roughly 1 minute per epoch on GPU, so real
  data can be trained on immediately when it arrives.
- `generate_synthetic.py` and the font set remain, should a future
  experiment want to test a narrower intervention (for example, synthetic
  data mixed with real data rather than replacing it).
- The 14-crop verified test set and `fill_labels.py` give a repeatable
  evaluation.

**Production continues to use `microsoft/trocr-base-handwritten`.**
Neither fine-tuned checkpoint is fit for use.

---

## Relationship to the other experiments

This is the third measured negative result:

| Experiment | Intervention | Outcome |
|---|---|---|
| 1 | Constrained decoding, beam search | No improvement; constrained output was plausible-but-wrong |
| 2 | Multi-candidate preprocessing | Harmful - pushed a wrong value above the review threshold |
| 3 | Synthetic fine-tuning | Harmful - 44.5% to 12.5% |

All three converge on the same finding: **the limitation is the source
material and the absence of real labelled data, not the decoding strategy,
the preprocessing, or the training volume.** Each was tested and measured
rather than assumed, which is what justifies prioritising data collection
over further algorithmic work.

---

## Environment note

GPU training required a PyTorch build matching the card's compute
capability. Two failure modes are worth recording, since neither is
obvious:

1. The default `pip install torch` installs a CPU-only build. Training
   works but is roughly 30x slower.
2. A CUDA build that does not include kernels for the specific GPU
   architecture will report `torch.cuda.is_available() == True` and then
   fail at training time with `no kernel image is available for execution
   on the device`.

Because of the second case, availability is not a sufficient check.
Verify with an actual computation:

    python -c "import torch; x=torch.randn(100,100).cuda(); print((x@x).sum().item())"

The correct build depends on the GPU and Python version; see
https://pytorch.org/get-started/locally/. Selecting the matching CUDA
build reduced training from roughly 32 minutes per epoch to about 1.
