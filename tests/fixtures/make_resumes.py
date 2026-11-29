"""Generates the resume fixtures used by tests (run: python3 tests/fixtures/make_resumes.py)."""
import os
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
here = os.path.dirname(os.path.abspath(__file__))

c = canvas.Canvas(os.path.join(here, 'resume.pdf'), pagesize=letter)
c.setFont('Helvetica-Bold', 22); c.drawString(72, 720, 'ADA LOVELACE')
c.setFont('Helvetica', 10)
c.drawString(72, 700, 'Austin, Texas 78701'); c.drawString(220, 700, 'ada@example.com'); c.drawString(360, 700, '(512) 555-0100')
c.drawString(72, 686, 'LinkedIn'); c.linkURL('https://www.linkedin.com/in/ada-lovelace', (70, 683, 115, 696))
c.drawString(130, 686, 'github.com/adalove')
c.setFont('Helvetica-Bold', 12); c.drawString(72, 650, 'EXPERIENCE')
c.setFont('Helvetica', 10); c.drawString(72, 634, 'Engines Ltd - Staff Engineer        2019 - Present')
c.drawString(72, 620, 'Call center: 1-800-555-0199 x12 (2015 - 2018)')
c.showPage()
c.setFont('Helvetica', 10); c.drawString(72, 720, 'EDUCATION  University of London, BSc Mathematics')
c.save()

c = canvas.Canvas(os.path.join(here, 'scanned.pdf'), pagesize=letter)
c.rect(72, 600, 300, 100, fill=1); c.save()

from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
d = Document()
d.add_paragraph('Grace Hopper')
p = d.add_paragraph('Arlington, VA 22201\tgrace@example.org\t+1 (703) 555-0142\t')
rid = d.part.relate_to('https://www.linkedin.com/in/gracehopper', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink', is_external=True)
h = OxmlElement('w:hyperlink'); h.set(qn('r:id'), rid)
r = OxmlElement('w:r'); t = OxmlElement('w:t'); t.text = 'LinkedIn'; r.append(t); h.append(r); p._p.append(h)
d.add_paragraph('EXPERIENCE'); d.add_paragraph('US Navy — Rear Admiral')
d.save(os.path.join(here, 'resume.docx'))
