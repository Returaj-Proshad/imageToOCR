# Bangla OCR → Word Document Pipeline

Feed question paper images via Postman → get structured `.docx` files in your PC folder.

---

## Project Structure

```
bangla_ocr_api/
├── main.py                          ← FastAPI server (endpoints)
├── processor.py                     ← Full OCR + Word pipeline
├── requirements.txt                 ← Python dependencies
├── setup.sh                         ← One-time install script
├── run.sh                           ← Start the server
├── Bangla_OCR_Postman_Collection.json  ← Import into Postman
└── generated_docs/                  ← Your Word files appear here
    └── diagrams/                    ← Cropped diagram images
```

---

## Setup (One Time)

### Step 1 — Install Python packages + Tesseract

**Ubuntu/Linux:**
```bash
sudo apt-get install tesseract-ocr tesseract-ocr-ben
pip install -r requirements.txt
```

**macOS:**
```bash
brew install tesseract tesseract-lang
pip install -r requirements.txt
```

**Windows:**
1. Download Tesseract installer: https://github.com/UB-Mannheim/tesseract/wiki
2. During install, check **Bengali** in the language list
3. Add Tesseract to your PATH
4. `pip install -r requirements.txt`

### Step 2 — Verify Tesseract has Bangla
```bash
tesseract --list-langs
# Should include: ben
```

---

## Running the Server

```bash
bash run.sh
# or
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Server starts at: **http://localhost:8000**

---

## Using with Postman

### Option A — Import the Collection
1. Open Postman
2. Click **Import** → select `Bangla_OCR_Postman_Collection.json`
3. All 5 requests are ready to use

### Option B — Manual Setup

#### Single Image Upload
```
POST http://localhost:8000/ocr/single
Body: form-data
  Key: file   Type: File   Value: <your image>
```

**Response:**
```json
{
  "status": "success",
  "input_file": "question_paper.jpg",
  "word_file": "generated_docs/question_paper_a1b2c3.docx",
  "questions_found": 10,
  "images_found": 2,
  "download_url": "/ocr/download/question_paper_a1b2c3.docx",
  "local_path": "generated_docs/question_paper_a1b2c3.docx"
}
```

Then open `generated_docs/question_paper_a1b2c3.docx` directly from your PC folder.

#### Batch Upload (Multiple Images → One Word File)
```
POST http://localhost:8000/ocr/batch
Body: form-data
  Key: files   Type: File   Value: image1.jpg
  Key: files   Type: File   Value: image2.jpg
  Key: files   Type: File   Value: image3.jpg
```

#### Download via API
```
GET http://localhost:8000/ocr/download/question_paper_a1b2c3.docx
```

#### List All Generated Files
```
GET http://localhost:8000/ocr/list
```

---

## What the Pipeline Does

```
Your Image (Postman)
       │
       ▼
  1. Preprocess
     • Grayscale
     • Upscale if small
     • Denoise
     • Adaptive threshold (handles uneven lighting)
     • Deskew (auto-correct rotation)
       │
       ▼
  2. Region Detection (OpenCV)
     • Finds text blocks vs diagram/figure areas
     • Separates content for targeted OCR
       │
       ▼
  3. OCR (Tesseract)
     • Language: ben+eng (Bangla + English mixed)
     • PSM 6: Assume uniform block of text
       │
       ▼
  4. Question Extraction
     • Detects question numbers (Bangla + English)
     • Extracts marks/points [5 marks] (10)
     • Parses sub-parts (a/b/c or ক/খ/গ)
       │
       ▼
  5. Diagram Cropping (OpenCV)
     • Identifies non-text regions
     • Crops and saves as PNG
       │
       ▼
  6. Word Document (python-docx)
     • Structured layout with question numbers
     • Embedded diagrams
     • Page numbers in footer
     • Marks shown in blue
       │
       ▼
  generated_docs/yourfile.docx  ✅
```

---

## Improving OCR Accuracy

If Bangla text quality is poor, try these in `processor.py`:

### Better Tesseract config
```python
# In __init__, change:
self.tesseract_config = r'--oem 1 --psm 6 -l ben+eng'
#                              ^^^
#                              oem 1 = LSTM neural net only (better for Bangla)
```

### Use LSTM-trained Bangla data
Download high-accuracy model:
```bash
# Replace standard ben.traineddata with best version
wget https://github.com/tesseract-ocr/tessdata_best/raw/main/ben.traineddata
sudo mv ben.traineddata /usr/share/tesseract-ocr/5/tessdata/
```

### Preprocessing tweaks (in preprocess_image)
- Increase upscale: change `1500` to `2000` for small/low-res images
- Change threshold block size: `31` → `51` for noisy images

---

## Swagger UI (Alternative to Postman)

Open in browser: **http://localhost:8000/docs**

You can upload images and test all endpoints directly in the browser.

---

## Output Location

All Word files are saved to:
```
bangla_ocr_api/generated_docs/
```

You can change this in `main.py`:
```python
OUTPUT_DIR = Path("C:/Users/YourName/Documents/ocr_output")  # Windows
OUTPUT_DIR = Path("/home/user/ocr_output")                   # Linux
```
