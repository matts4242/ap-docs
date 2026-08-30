"""
AP-Docs — accounts payable invoice automation pipeline.

Public surface:
    pipeline.run()   — process the inbox end-to-end
    pipeline.run(skip_email=True, skip_qbo=True)  — local-only batch run
"""

__version__ = "1.0.0"
