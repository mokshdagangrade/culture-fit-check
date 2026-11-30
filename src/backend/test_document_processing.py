import base64
from io import BytesIO
import os
import shutil
import subprocess
import unittest
from unittest.mock import patch
import pymupdf
from PIL import Image, ImageDraw, ImageFont
from document_processing import (extract_pdf, extract_pdf_pages, DocumentError,
                                 select_document_passages, MAX_BYTES, MAX_PAGES)


def digital_pdf(text='Product facts: Field shoe. Price USD 89. Synthetic upper and rubber sole.'):
    doc=pymupdf.open();page=doc.new_page();page.insert_text((50,80),text,fontsize=14)
    return doc.tobytes()


def scanned_page(doc):
    image=Image.new('RGB',(1400,700),'white');draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',45) if os.path.exists('/System/Library/Fonts/Supplemental/Arial.ttf') else ImageFont.load_default(size=45)
    draw.text((60,100),'PRODUCT SPECIFICATIONS\nModel: Field Shoe\nPrice: USD 89\nMaterial: Cotton upper',font=font,fill='black',spacing=20)
    stream=BytesIO();image.save(stream,format='PNG')
    page=doc.new_page(width=700,height=350);page.insert_image(page.rect,stream=stream.getvalue())


class DocumentTests(unittest.TestCase):
    def test_digital_pdf_and_worker_process(self):
        result=extract_pdf(digital_pdf())
        self.assertEqual(result['page_count'],1)
        self.assertIn('USD 89',result['pages'][0]['text'])
        self.assertEqual(result['ocr_pages'],[])
        self.assertEqual(result['status'],'ready')

    @unittest.skipUnless(shutil.which('tesseract'),'Tesseract not installed')
    def test_real_scanned_pdf_ocr(self):
        doc=pymupdf.open();scanned_page(doc)
        result=extract_pdf(doc.tobytes())
        self.assertIn('USD 89',result['pages'][0]['text'])
        self.assertEqual(result['ocr_pages'],[1])

    @unittest.skipUnless(shutil.which('tesseract'),'Tesseract not installed')
    def test_mixed_pdf_keeps_page_provenance(self):
        doc=pymupdf.open(stream=digital_pdf(),filetype='pdf');scanned_page(doc)
        result=extract_pdf(doc.tobytes())
        self.assertEqual(result['page_count'],2)
        self.assertEqual(result['pages'][0]['method'],'text')
        self.assertEqual(result['pages'][1]['method'],'ocr')

    def test_missing_ocr_engine_is_actionable(self):
        import pytesseract
        doc=pymupdf.open();scanned_page(doc)
        with patch('document_processing.ocr_page',side_effect=pytesseract.TesseractNotFoundError()):
            with self.assertRaisesRegex(DocumentError,'Install Tesseract'):
                extract_pdf_pages(doc.tobytes())

    def test_partial_ocr_is_reported(self):
        import pytesseract
        doc=pymupdf.open(stream=digital_pdf(),filetype='pdf');scanned_page(doc)
        with patch('document_processing.ocr_page',side_effect=pytesseract.TesseractNotFoundError()):
            result=extract_pdf_pages(doc.tobytes())
        self.assertEqual(result['status'],'partial')
        self.assertIn('Page 2',result['warnings'][0])

    def test_encrypted_pdf(self):
        doc=pymupdf.open(stream=digital_pdf(),filetype='pdf')
        data=doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,owner_pw='owner',user_pw='secret')
        with self.assertRaisesRegex(DocumentError,'password-protected'):extract_pdf(data)

    def test_invalid_and_oversized_files(self):
        for data in [b'not pdf',b'%PDF-fake',b'%PDF-'+b'x'*MAX_BYTES]:
            with self.subTest(length=len(data)),self.assertRaises(DocumentError):extract_pdf(data)

    def test_page_limit(self):
        doc=pymupdf.open()
        for _ in range(MAX_PAGES+1):doc.new_page()
        with self.assertRaisesRegex(DocumentError,'Split longer'):extract_pdf(doc.tobytes())

    def test_worker_timeout(self):
        with patch('document_processing.subprocess.run',side_effect=subprocess.TimeoutExpired('worker',90)):
            with self.assertRaisesRegex(DocumentError,'timed out'):extract_pdf(digital_pdf())

    def test_relevant_later_page_selected_and_budgeted(self):
        docs=[{'name':'spec.pdf','pages':[{'page':1,'text':'Company history. '*1000},
            {'page':9,'text':'Field shoe waterproofing warranty information.', 'method':'ocr'}]}]
        excerpts=select_document_passages(docs,'shoe warranty',budget=70)
        self.assertEqual(excerpts[0]['page'],9)
        self.assertEqual(excerpts[0]['method'],'ocr')
        self.assertLessEqual(sum(len(e['text']) for e in excerpts),70)


if __name__=='__main__':unittest.main()
