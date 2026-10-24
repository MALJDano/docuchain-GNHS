"""
DocuChain Form 137 Custom Model Training & Inference Suite (`backend/CV/training/`).

Provides:
1. Stage 1 — Form 137 Field & Layout Detector (`form137_detector.pkl` + YOLO format dataset)
2. Stage 2 — Multi-Engine Candidate Arbitrator (`ensemble_arbitrator.pkl`)
3. Stage 3 — Form 137 Field Recognition & Optical Post-Correction Model (`ocr_recognition_model.pkl`)
4. Live Model Lab Engine & Production Pipeline Bridge (`model_lab_engine.py`)
"""
