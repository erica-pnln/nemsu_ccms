#!/usr/bin/env python3
"""
Test script to debug Word export functionality
"""

import sys
import os
sys.path.append('.')

try:
    from docx import Document
    from docx.shared import Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from io import BytesIO
    print("All imports successful")
except ImportError as e:
    print(f"Import error: {e}")
    sys.exit(1)

# Test basic document creation
try:
    document = Document()
    print("Document created successfully")
    
    # Add title
    title = document.add_heading('Test Document', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    print("Title added successfully")
    
    # Add some content
    document.add_heading('Test Section', level=1)
    document.add_paragraph('Test paragraph')
    print("Content added successfully")
    
    # Add table
    table = document.add_table(rows=2, cols=2)
    table.style = 'Table Grid'
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = 'Header 1'
    hdr_cells[1].text = 'Header 2'
    row_cells = table.rows[1].cells
    row_cells[0].text = 'Data 1'
    row_cells[1].text = 'Data 2'
    print("Table added successfully")
    
    # Save to buffer
    buffer = BytesIO()
    document.save(buffer)
    buffer.seek(0)
    print("Document saved to buffer successfully")
    
    # Check buffer size
    buffer_size = len(buffer.getvalue())
    print(f"Buffer size: {buffer_size} bytes")
    
    if buffer_size > 0:
        print("Word export functionality is working correctly")
    else:
        print("Buffer is empty - there might be an issue")
        
except Exception as e:
    print(f"Error during Word export test: {e}")
    import traceback
    traceback.print_exc()
