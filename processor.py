"""
Image Processing Pipeline
==========================
Handles: preprocessing → text detection → OCR → diagram extraction → Word generation
"""

import cv2
import numpy as np
import pytesseract
from PIL import Image
from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
import logging
import uuid
import re
from datetime import datetime
from typing import List, Tuple, Optional

logger = logging.getLogger(__name__)


class ImageProcessor:
    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.diagrams_dir = output_dir / "diagrams"
        self.diagrams_dir.mkdir(exist_ok=True)

        # Tesseract config for Bangla + English mixed content
        self.tesseract_config = r'--oem 3 --psm 6 -l ben+eng'
        self.tesseract_config_single = r'--oem 3 --psm 3 -l ben+eng'

    # ─── Preprocessing ────────────────────────────────────────────────────────

    def preprocess_image(self, img: np.ndarray) -> np.ndarray:
        """Full preprocessing pipeline for better OCR accuracy"""
        # 1. Convert to grayscale
        if len(img.shape) == 3:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        else:
            gray = img.copy()

        # 2. Upscale if image is small (OCR works better on larger images)
        h, w = gray.shape
        if w < 1000:
            scale = 1500 / w
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

        # 3. Denoise
        denoised = cv2.fastNlMeansDenoising(gray, h=10)

        # 4. Adaptive thresholding (handles uneven lighting)
        thresh = cv2.adaptiveThreshold(
            denoised, 255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            31, 10
        )

        # 5. Deskew
        thresh = self._deskew(thresh)

        return thresh

    def _deskew(self, img: np.ndarray) -> np.ndarray:
        """Correct image skew using Hough line transform"""
        try:
            coords = np.column_stack(np.where(img < 128))  # dark pixels
            if len(coords) < 100:
                return img
            angle = cv2.minAreaRect(coords)[-1]
            if angle < -45:
                angle = 90 + angle
            if abs(angle) < 0.5:
                return img
            (h, w) = img.shape
            center = (w // 2, h // 2)
            M = cv2.getRotationMatrix2D(center, angle, 1.0)
            rotated = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC,
                                     borderMode=cv2.BORDER_REPLICATE)
            return rotated
        except Exception:
            return img

    # ─── Region Detection ─────────────────────────────────────────────────────

    def detect_regions(self, img_bgr: np.ndarray) -> dict:
        """
        Detect text blocks vs diagram/image regions.
        Returns {'text_regions': [...], 'diagram_regions': [...]}
        """
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if len(img_bgr.shape) == 3 else img_bgr
        h, w = gray.shape

        # Threshold to find connected components
        _, binary = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)

        # Dilate horizontally to merge text lines
        horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (40, 1))
        dilated_h = cv2.dilate(binary, horiz_kernel, iterations=3)

        # Dilate both axes to find large blocks (diagrams)
        block_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (20, 20))
        dilated_block = cv2.dilate(binary, block_kernel, iterations=5)

        contours, _ = cv2.findContours(dilated_block, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        text_regions = []
        diagram_regions = []

        for cnt in contours:
            x, y, rw, rh = cv2.boundingRect(cnt)
            area = rw * rh
            aspect = rw / rh if rh > 0 else 0

            # Skip very small regions
            if area < 500 or rw < 30 or rh < 10:
                continue

            # Crop the region and analyze
            region_crop = gray[y:y+rh, x:x+rw]
            text_density = self._estimate_text_density(region_crop)

            # Classify: high text density → text block, else → diagram
            if text_density > 0.3 or (aspect > 4 and rh < 100):
                text_regions.append((x, y, rw, rh))
            else:
                # Only treat as diagram if reasonably large
                if area > (w * h * 0.01):
                    diagram_regions.append((x, y, rw, rh))
                else:
                    text_regions.append((x, y, rw, rh))

        # Sort top-to-bottom
        text_regions.sort(key=lambda r: r[1])
        diagram_regions.sort(key=lambda r: r[1])

        return {"text_regions": text_regions, "diagram_regions": diagram_regions}

    def _estimate_text_density(self, region: np.ndarray) -> float:
        """Estimate what fraction of a region looks like text"""
        _, binary = cv2.threshold(region, 200, 255, cv2.THRESH_BINARY_INV)
        text_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 1))
        text_mask = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, text_kernel)
        return np.sum(text_mask > 0) / text_mask.size

    # ─── OCR ──────────────────────────────────────────────────────────────────

    def run_ocr(self, preprocessed: np.ndarray) -> str:
        """Run Tesseract OCR on preprocessed image"""
        pil_img = Image.fromarray(preprocessed)
        try:
            text = pytesseract.image_to_string(pil_img, config=self.tesseract_config)
            return text.strip()
        except Exception as e:
            logger.warning(f"OCR failed: {e}")
            return ""

    def extract_questions(self, text: str) -> List[dict]:
        """
        Parse OCR text into structured question blocks.
        Detects: question numbers, sub-parts (a/b/c or ক/খ/গ), marks
        """
        questions = []
        lines = text.split('\n')

        # Patterns for question numbers (handles Bangla + English numerals)
        q_patterns = [
            r'^[\d১২৩৪৫৬৭৮৯০]+[\.\)।]\s*',   # 1. or 1) or Bengali numerals
            r'^[Qq]uestion\s*[\d]+',              # "Question 1"
            r'^প্রশ্ন\s*[\d১-৯]+',              # Bangla "প্রশ্ন"
        ]

        current_question = None
        buffer = []

        for line in lines:
            line = line.strip()
            if not line:
                continue

            is_question_start = any(re.match(p, line) for p in q_patterns)

            if is_question_start:
                # Save previous question
                if current_question is not None:
                    current_question["text"] = ' '.join(buffer).strip()
                    questions.append(current_question)

                # Start new question
                marks = self._extract_marks(line)
                current_question = {
                    "number": len(questions) + 1,
                    "text": "",
                    "marks": marks,
                    "raw_line": line
                }
                buffer = [line]
            else:
                buffer.append(line)

        # Don't forget last question
        if current_question is not None:
            current_question["text"] = ' '.join(buffer).strip()
            questions.append(current_question)

        # If no structured questions found, treat whole text as content
        if not questions and text.strip():
            questions = [{"number": 1, "text": text.strip(), "marks": None, "raw_line": ""}]

        return questions

    def _extract_marks(self, text: str) -> Optional[int]:
        """Extract marks/points from question text e.g. [5 marks] or (10)"""
        patterns = [
            r'\[(\d+)\s*(?:marks?|নম্বর)?\]',
            r'\((\d+)\s*(?:marks?|নম্বর)?\)',
            r'(\d+)\s*নম্বর',
            r'(\d+)\s*marks?',
        ]
        for p in patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                return int(m.group(1))
        return None

    # ─── Diagram Extraction ───────────────────────────────────────────────────

    def crop_diagrams(self, img_bgr: np.ndarray, regions: List[Tuple]) -> List[Path]:
        """Crop and save diagram regions, return file paths"""
        paths = []
        for i, (x, y, w, h) in enumerate(regions):
            crop = img_bgr[y:y+h, x:x+w]
            # Add a small border
            crop = cv2.copyMakeBorder(crop, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
            path = self.diagrams_dir / f"diagram_{uuid.uuid4().hex[:8]}.png"
            cv2.imwrite(str(path), crop)
            paths.append(path)
        return paths

    # ─── Word Document Generation ─────────────────────────────────────────────

    def create_word_document(
        self,
        questions: List[dict],
        diagram_paths: List[Path],
        source_name: str,
        output_path: Path
    ) -> Path:
        """Generate a structured Word document from extracted questions"""
        doc = Document()

        # ── Page setup ──
        section = doc.sections[0]
        section.page_height = Pt(841.89 * 0.75)  # A4
        section.page_width = Pt(595.27 * 0.75)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)

        # ── Title ──
        title = doc.add_heading("Question Paper", level=0)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER

        meta = doc.add_paragraph()
        meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
        meta_run = meta.add_run(f"Extracted from: {source_name}  |  {datetime.now().strftime('%d %B %Y')}")
        meta_run.font.size = Pt(9)
        meta_run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)

        doc.add_paragraph()  # spacer

        # ── Diagrams (if any) at top ──
        if diagram_paths:
            doc.add_heading("Diagrams / Figures", level=2)
            for i, dpath in enumerate(diagram_paths):
                try:
                    img_para = doc.add_paragraph()
                    img_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    run = img_para.add_run()
                    run.add_picture(str(dpath), width=Inches(4.5))
                    cap = doc.add_paragraph(f"Figure {i+1}")
                    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cap.runs[0].font.size = Pt(9)
                    cap.runs[0].font.italic = True
                except Exception as e:
                    logger.warning(f"Could not embed diagram {dpath}: {e}")

            doc.add_paragraph()  # spacer

        # ── Questions ──
        if questions:
            doc.add_heading("Questions", level=2)

        for q in questions:
            # Question header paragraph
            q_para = doc.add_paragraph()
            if q.get("marks"):
                q_run = q_para.add_run(f"Q{q['number']}.  ")
                q_run.bold = True
                marks_run = q_para.add_run(f"[{q['marks']} marks]")
                marks_run.bold = True
                marks_run.font.color.rgb = RGBColor(0x1F, 0x5C, 0x99)
            else:
                q_run = q_para.add_run(f"Q{q['number']}.  ")
                q_run.bold = True

            # Question text
            text_para = doc.add_paragraph()
            text_para.paragraph_format.left_indent = Inches(0.3)
            text_run = text_para.add_run(q.get("text", ""))
            text_run.font.size = Pt(11)

            doc.add_paragraph()  # spacer between questions

        # ── Footer ──
        self._add_footer(doc)

        doc.save(str(output_path))
        logger.info(f"Word document saved: {output_path}")
        return output_path

    def _add_footer(self, doc: Document):
        """Add page number footer"""
        section = doc.sections[0]
        footer = section.footer
        footer_para = footer.paragraphs[0]
        footer_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        footer_para.add_run("Page ").font.size = Pt(8)
        # Add page number field
        fldChar = OxmlElement('w:fldChar')
        fldChar.set(qn('w:fldCharType'), 'begin')
        instrText = OxmlElement('w:instrText')
        instrText.text = 'PAGE'
        fldChar2 = OxmlElement('w:fldChar')
        fldChar2.set(qn('w:fldCharType'), 'end')
        run = footer_para.add_run()
        run._r.append(fldChar)
        run._r.append(instrText)
        run._r.append(fldChar2)

    # ─── Main Entry Points ────────────────────────────────────────────────────

    def process_single(self, image_path: Path, original_name: str) -> dict:
        """Full pipeline for a single image"""
        img_bgr = cv2.imread(str(image_path))
        if img_bgr is None:
            raise ValueError(f"Cannot read image: {image_path}")

        # Detect regions
        regions = self.detect_regions(img_bgr)

        # Preprocess and OCR
        preprocessed = self.preprocess_image(img_bgr)
        text = self.run_ocr(preprocessed)
        logger.info(f"OCR extracted {len(text)} characters")

        # Extract questions
        questions = self.extract_questions(text)

        # Crop diagrams
        diagram_paths = self.crop_diagrams(img_bgr, regions["diagram_regions"])

        # Generate Word doc
        base_name = Path(original_name).stem
        output_path = self.output_dir / f"{base_name}_{uuid.uuid4().hex[:6]}.docx"
        self.create_word_document(questions, diagram_paths, original_name, output_path)

        return {
            "word_file": str(output_path),
            "questions_found": len(questions),
            "images_found": len(diagram_paths)
        }

    def process_batch(self, image_paths: List[Tuple[Path, str]]) -> dict:
        """Full pipeline for multiple images → one combined Word doc"""
        all_questions = []
        all_diagrams = []

        for image_path, original_name in image_paths:
            img_bgr = cv2.imread(str(image_path))
            if img_bgr is None:
                logger.warning(f"Skipping unreadable image: {image_path}")
                continue

            regions = self.detect_regions(img_bgr)
            preprocessed = self.preprocess_image(img_bgr)
            text = self.run_ocr(preprocessed)
            questions = self.extract_questions(text)

            # Renumber questions for combined doc
            offset = len(all_questions)
            for q in questions:
                q["number"] += offset
            all_questions.extend(questions)

            diagrams = self.crop_diagrams(img_bgr, regions["diagram_regions"])
            all_diagrams.extend(diagrams)

        # Generate combined Word doc
        output_path = self.output_dir / f"batch_{uuid.uuid4().hex[:8]}.docx"
        self.create_word_document(all_questions, all_diagrams, f"{len(image_paths)} images", output_path)

        return {
            "word_file": str(output_path),
            "questions_found": len(all_questions),
            "images_found": len(all_diagrams)
        }
