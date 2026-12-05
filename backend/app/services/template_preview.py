"""Rasterize one page of a template's native Word/WPS PDF export."""
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPdf import QPdfDocument


def preview_page(path: Path, page: int | None = None) -> bytes | int:
    pdf = QPdfDocument(None)
    try:
        if pdf.load(str(path)) != QPdfDocument.Error.None_ or not pdf.pageCount():
            raise ValueError("Cannot open the template preview")
        if page is None:
            return pdf.pageCount()
        if not 1 <= page <= pdf.pageCount():
            raise FileNotFoundError("Template page not found")
        size = pdf.pagePointSize(page - 1).toSize().scaled(QSize(1250, 1600), Qt.KeepAspectRatio)
        image = QImage(size, QImage.Format_RGB32)
        image.fill(Qt.white)
        with QPainter(image) as painter:
            painter.drawImage(0, 0, pdf.render(page - 1, size))
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        if not image.save(buf, "PNG"):
            raise ValueError("Cannot render the template preview")
        return bytes(buf.data())
    finally:
        pdf.close()
