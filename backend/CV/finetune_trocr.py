#!/usr/bin/env python3
"""
TrOCR Fine-Tuning Script
===========================
Fine-tunes microsoft/trocr-base-handwritten on your own labeled Form 137
crops (from label_tool.py + hand-filled labels.csv), so the model adapts
to your actual students' handwriting instead of relying on the generic
pretrained model.

WHY THIS EXISTS:
The baseline TrOCR model (tested via hwr_trocr.py / hwr_accuracy.py) is
trained on general handwriting datasets, not Filipino students' handwriting
on this specific form. Fine-tuning on even 50-150 labeled examples can
meaningfully improve accuracy toward your 80% target.

Usage:
    python finetune_trocr.py ./dataset -o ./finetuned_model --epochs 10

Requirements:
    pip install torch transformers datasets accelerate

This needs a reasonable amount of compute - a GPU is strongly recommended.
On CPU-only, this WILL run but could take hours even for a small dataset.
If you don't have a GPU available, Google Colab's free tier (with a GPU
runtime) is a practical option - upload dataset/ there and run this script.
"""

import argparse
import csv
import os

from PIL import Image


def load_dataset_from_csv(dataset_dir: str, val_split: float = 0.15):
    """
    Load labeled crops from dataset/labels.csv (produced by label_tool.py),
    skipping any row where the label is empty (not yet labeled, or
    intentionally left blank because the crop was unusable).

    Splits into train/validation sets. With small datasets, val_split may
    need to be adjusted (or set to 0) if you don't have enough examples
    per field to spare any for validation - the script will warn you.
    """
    labels_path = os.path.join(dataset_dir, "labels.csv")
    images_dir = os.path.join(dataset_dir, "images")

    if not os.path.isfile(labels_path):
        raise FileNotFoundError(f"{labels_path} not found. Run label_tool.py first.")

    examples = []
    with open(labels_path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            label = row["label"].strip()
            if not label:
                continue
            img_path = os.path.join(images_dir, row["crop_filename"])
            if not os.path.isfile(img_path):
                print(f"  WARNING: {img_path} referenced in labels.csv but missing on disk, skipping.")
                continue
            examples.append({"image_path": img_path, "text": label, "field": row["field_name"]})

    if len(examples) == 0:
        raise ValueError(
            "No labeled examples found (labels.csv 'label' column is empty). "
            "Fill in some labels before fine-tuning."
        )

    print(f"Loaded {len(examples)} labeled example(s).")
    if len(examples) < 30:
        print(f"  WARNING: {len(examples)} examples is quite small for fine-tuning. "
              f"Results may be unstable. Consider labeling more before trusting this run.")

    import random
    random.seed(42)
    random.shuffle(examples)

    n_val = max(1, int(len(examples) * val_split)) if len(examples) >= 10 else 0
    if n_val == 0:
        print("  Dataset too small for a validation split - training on all examples, "
              "no held-out accuracy check during training.")
    val_examples = examples[:n_val]
    train_examples = examples[n_val:]

    print(f"  Train: {len(train_examples)}  |  Validation: {len(val_examples)}")
    return train_examples, val_examples


def build_torch_dataset(examples, processor, max_target_length=32):
    """
    Wraps our example list in a torch Dataset that TrOCR's Trainer can
    consume: loads the image, runs it through the processor (resize/
    normalize to what the model expects), and tokenizes the label text.
    """
    import torch
    from torch.utils.data import Dataset

    class HandwritingDataset(Dataset):
        def __len__(self):
            return len(examples)

        def __getitem__(self, idx):
            example = examples[idx]
            image = Image.open(example["image_path"]).convert("RGB")
            pixel_values = processor(images=image, return_tensors="pt").pixel_values.squeeze()

            labels = processor.tokenizer(
                example["text"],
                padding="max_length",
                max_length=max_target_length,
                truncation=True,
            ).input_ids
            # Replace pad token id with -100 so it's ignored in the loss
            labels = [
                label if label != processor.tokenizer.pad_token_id else -100
                for label in labels
            ]
            return {"pixel_values": pixel_values, "labels": torch.tensor(labels)}

    return HandwritingDataset()


def main():
    parser = argparse.ArgumentParser(
        description="Fine-tune TrOCR on your labeled Form 137 handwriting dataset."
    )
    parser.add_argument("dataset_dir", help="Directory containing images/ and labels.csv "
                                             "(output of label_tool.py)")
    parser.add_argument("-o", "--output-dir", required=True,
                         help="Where to save the fine-tuned model checkpoint")
    parser.add_argument("--base-model", default="microsoft/trocr-base-handwritten",
                         help="Starting model to fine-tune from (default: %(default)s)")
    parser.add_argument("--epochs", type=int, default=10,
                         help="Training epochs (default: %(default)s). Small datasets "
                              "may need more epochs; watch for overfitting (val loss "
                              "going up while train loss keeps dropping).")
    parser.add_argument("--batch-size", type=int, default=4,
                         help="Lower this if you get out-of-memory errors (default: %(default)s)")
    parser.add_argument("--learning-rate", type=float, default=5e-5)
    parser.add_argument("--val-split", type=float, default=0.15)
    args = parser.parse_args()

    print("Loading dataset...")
    train_examples, val_examples = load_dataset_from_csv(args.dataset_dir, args.val_split)

    print(f"\nLoading base model ({args.base_model})...")
    print("(First run downloads ~1.3GB from Hugging Face - needs internet access)")
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel, Seq2SeqTrainer, Seq2SeqTrainingArguments
    import torch

    processor = TrOCRProcessor.from_pretrained(args.base_model)
    model = VisionEncoderDecoderModel.from_pretrained(args.base_model)

    # Required config for TrOCR fine-tuning - without these the model
    # doesn't know how to start/pad/end generated sequences correctly.
    model.config.decoder_start_token_id = processor.tokenizer.cls_token_id
    model.config.pad_token_id = processor.tokenizer.pad_token_id
    model.config.vocab_size = model.config.decoder.vocab_size

    train_dataset = build_torch_dataset(train_examples, processor)
    val_dataset = build_torch_dataset(val_examples, processor) if val_examples else None

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"\nTraining device: {device}")
    if device == "cpu":
        print("  WARNING: no GPU detected. Fine-tuning on CPU will be SLOW - "
              "could take hours even for a small dataset. Consider Google Colab "
              "with a free GPU runtime if this is impractical.")

    training_args = Seq2SeqTrainingArguments(
        output_dir=args.output_dir,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        num_train_epochs=args.epochs,
        learning_rate=args.learning_rate,
        eval_strategy="epoch" if val_dataset else "no",
        save_strategy="epoch",
        save_total_limit=2,
        logging_steps=5,
        predict_with_generate=True,
        load_best_model_at_end=bool(val_dataset),
        metric_for_best_model="eval_loss" if val_dataset else None,
        fp16=(device == "cuda"),
        report_to=[],  # disable wandb/etc auto-logging
    )

    trainer = Seq2SeqTrainer(
        model=model,
        args=training_args,
        train_dataset=train_dataset,
        eval_dataset=val_dataset,
    )

    print("\nStarting training...\n")
    trainer.train()

    print(f"\nSaving fine-tuned model to {args.output_dir}...")
    model.save_pretrained(args.output_dir)
    processor.save_pretrained(args.output_dir)

    print(f"\nDone. To use this model, point hwr_trocr.py / hwr_accuracy.py at it:")
    print(f"  run_hwr(image, model_name='{args.output_dir}')")
    print(f"Or edit hwr_trocr.py's default model_name to '{args.output_dir}'.")
    print(f"\nRe-run hwr_accuracy.py against this fine-tuned model to see if it")
    print(f"actually improved over the baseline - don't assume it did without checking.")


if __name__ == "__main__":
    main()
