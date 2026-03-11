#!/bin/bash
# ============================================================
# setup.sh — One-time setup for Bangla OCR → Word Pipeline
# ============================================================
# Run this ONCE to install everything:
#   bash setup.sh
# Then run the server:
#   bash run.sh
# ============================================================

echo "=========================================="
echo "  Bangla OCR → Word  |  Setup"
echo "=========================================="

# 1. Python packages
echo ""
echo "[1/3] Installing Python packages..."
pip install -r requirements.txt

# 2. Tesseract + Bangla language pack
echo ""
echo "[2/3] Installing Tesseract OCR + Bangla data..."

if [[ "$OSTYPE" == "darwin"* ]]; then
    # macOS
    brew install tesseract tesseract-lang
elif [[ -f /etc/debian_version ]]; then
    # Ubuntu/Debian
    sudo apt-get update -qq
    sudo apt-get install -y tesseract-ocr tesseract-ocr-ben
else
    echo "  ⚠  Unsupported OS. Install Tesseract manually:"
    echo "     https://tesseract-ocr.github.io/tessdoc/Installation.html"
    echo "     Then install the Bengali language data (ben.traineddata)"
fi

# 3. Verify Tesseract
echo ""
echo "[3/3] Verifying Tesseract..."
if command -v tesseract &> /dev/null; then
    echo "  ✅ Tesseract installed: $(tesseract --version | head -1)"
    if tesseract --list-langs 2>/dev/null | grep -q "ben"; then
        echo "  ✅ Bengali (ben) language data found"
    else
        echo "  ❌ Bengali language data NOT found!"
        echo "     Install: sudo apt-get install tesseract-ocr-ben"
        echo "     Or download ben.traineddata from:"
        echo "     https://github.com/tesseract-ocr/tessdata"
    fi
else
    echo "  ❌ Tesseract not found! Please install it manually."
fi

echo ""
echo "=========================================="
echo "  Setup complete!"
echo "  Start the server: bash run.sh"
echo "=========================================="
