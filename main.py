"""
Bangla OCR → Word Document Pipeline
=====================================
Feed images via Postman → get .docx output in /generated_docs/

Endpoints:
  POST /ocr/single   - Single image upload → Word file
  POST /ocr/batch    - Multiple images → one Word file
  GET  /docs         - FastAPI Swagger UI (test in browser)
"""

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path
import shutil
import uuid
import logging
from typing import List

from processor import ImageProcessor

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Bangla OCR → Word API",
    description="Upload question paper images → get structured .docx files",
    version="1.0.0"
)

OUTPUT_DIR = Path("generated_docs")
OUTPUT_DIR.mkdir(exist_ok=True)

processor = ImageProcessor(output_dir=OUTPUT_DIR)


@app.get("/")
def root():
    return {
        "status": "running",
        "endpoints": {
            "single_image": "POST /ocr/single",
            "batch_images": "POST /ocr/batch",
            "download": "GET /ocr/download/{filename}",
            "swagger_ui": "GET /docs"
        }
    }


@app.post("/ocr/single")
async def ocr_single(file: UploadFile = File(...)):
    """
    Upload a single question paper image → returns path to generated .docx

    Use in Postman:
    - Method: POST
    - URL: http://localhost:8000/ocr/single
    - Body: form-data → key=file, value=<your image>
    """
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Only image files are accepted")

    # Save uploaded file
    temp_path = OUTPUT_DIR / f"temp_{uuid.uuid4().hex}_{file.filename}"
    try:
        with open(temp_path, "wb") as f:
            shutil.copyfileobj(file.file, f)
        logger.info(f"Processing image: {file.filename}")

        # Process image → Word
        result = processor.process_single(temp_path, original_name=file.filename)

        return {
            "status": "success",
            "input_file": file.filename,
            "word_file": result["word_file"],
            "questions_found": result["questions_found"],
            "images_found": result["images_found"],
            "download_url": f"/ocr/download/{Path(result['word_file']).name}",
            "local_path": str(Path("generated_docs") / Path(result['word_file']).name)
        }
    except Exception as e:
        logger.error(f"Processing failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if temp_path.exists():
            temp_path.unlink()


@app.post("/ocr/batch")
async def ocr_batch(files: List[UploadFile] = File(...)):
    """
    Upload multiple images → one combined .docx with all questions

    Use in Postman:
    - Method: POST
    - URL: http://localhost:8000/ocr/batch
    - Body: form-data → key=files (select multiple images)
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    temp_paths = []
    try:
        for file in files:
            if not file.content_type.startswith("image/"):
                raise HTTPException(status_code=400, detail=f"{file.filename} is not an image")
            temp_path = OUTPUT_DIR / f"temp_{uuid.uuid4().hex}_{file.filename}"
            with open(temp_path, "wb") as f:
                shutil.copyfileobj(file.file, f)
            temp_paths.append((temp_path, file.filename))

        logger.info(f"Batch processing {len(files)} images")
        result = processor.process_batch(temp_paths)

        return {
            "status": "success",
            "images_processed": len(files),
            "word_file": result["word_file"],
            "total_questions": result["questions_found"],
            "download_url": f"/ocr/download/{Path(result['word_file']).name}",
            "local_path": str(Path("generated_docs") / Path(result['word_file']).name)
        }
    except Exception as e:
        logger.error(f"Batch processing failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        for path, _ in temp_paths:
            if path.exists():
                path.unlink()


@app.get("/ocr/download/{filename}")
def download_file(filename: str):
    """Download a generated Word file by filename"""
    file_path = OUTPUT_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(
        path=file_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=filename
    )


@app.get("/ocr/list")
def list_generated():
    """List all generated Word documents"""
    files = list(OUTPUT_DIR.glob("*.docx"))
    return {
        "count": len(files),
        "files": [{"name": f.name, "size_kb": round(f.stat().st_size / 1024, 1)} for f in sorted(files)]
    }
