#!/bin/bash
# ============================================================
# run.sh — Start the Bangla OCR API server
# ============================================================
echo "Starting Bangla OCR API..."
echo "  Swagger UI: http://localhost:8000/docs"
echo "  Postman:    http://localhost:8000/ocr/single"
echo ""
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
