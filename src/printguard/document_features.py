"""Bounded, read-only inventory of document-level PDF features.

This is not malware detection or a PDF/X validator. We inspect selected
catalog/name-tree/form/annotation dictionaries only, never execute actions,
fetch URLs, extract attachments, or call stream.get_data(). The underlying
PDF parser can still decode object streams while resolving references.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Iterable

from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

MAX_FEATURE_OBJECTS = 20000

_ROOT_KEYS = ("/OpenAction", "/AA", "/Names", "/AcroForm", "/AF", "/Collection")
_PAGE_KEYS = ("/Annots", "/AA", "/AF")
_SKIP_KEYS = {"/Parent", "/P", "/Pg", "/Pages", "/Resources", "/Contents",
              "/AP", "/Metadata", "/XObject", "/Thumb", "/Kids"}
# Name trees and form fields use /Kids; follow them, but not page trees
# (the root /Pages and parent links are never enqueued).
_SKIP_KEYS.remove("/Kids")
_EXTERNAL_ACTIONS = {"/Launch", "/GoToR", "/GoToE", "/SubmitForm", "/ImportData"}
_MEDIA_TYPES = {"/RichMedia", "/Movie", "/Sound", "/Screen", "/3D"}


def scan_document_features(reader: Any, pages: Iterable[Any],
                           max_objects: int = MAX_FEATURE_OBJECTS) -> dict:
    """Return detected feature codes and whether the bounded scan completed.

    A missing feature is not proof that a PDF contains no active content.
    Never include action payloads, URLs, or attachment names in reports.
    """
    if not isinstance(max_objects, int) or max_objects < 1:
        raise ValueError("max_objects must be a positive integer")
    queue = deque()
    features = set()
    references = set()
    containers = set()
    retained = []  # Keep direct-object identities stable during the walk.
    scheduled = 0
    visited = 0
    complete = True

    def add(value):
        nonlocal scheduled, complete
        if not isinstance(value, (IndirectObject, DictionaryObject, ArrayObject)):
            return
        if isinstance(value, IndirectObject):
            key = (value.idnum, value.generation)
            if key in references:
                return
        else:
            key = id(value)
            if key in containers:
                return
        if scheduled >= max_objects:
            complete = False
            return
        if isinstance(value, IndirectObject):
            references.add(key)
        else:
            containers.add(key)
            retained.append(value)
        scheduled += 1
        queue.append(value)

    try:
        root = reader.trailer["/Root"]
        if not isinstance(root, DictionaryObject):
            complete = False
        else:
            for key in _ROOT_KEYS:
                if key in root:
                    if key == "/AF":
                        features.add("attachments")
                    if key == "/Collection":
                        features.add("portfolio")
                    add(dict.get(root, key))
    except Exception:
        complete = False

    for page in pages:
        if scheduled >= max_objects:
            complete = False
            break
        try:
            for key in _PAGE_KEYS:
                if key in page:
                    if key == "/AF":
                        features.add("attachments")
                    add(dict.get(page, key))
        except Exception:
            complete = False

    while queue:
        obj = queue.popleft()
        visited += 1
        try:
            if isinstance(obj, IndirectObject):
                add(obj.get_object())
                continue
            if isinstance(obj, ArrayObject):
                for child in obj:
                    if scheduled >= max_objects:
                        complete = False
                        break
                    add(child)
                continue
            if not isinstance(obj, DictionaryObject):
                continue
            action = dict.get(obj, "/S")
            subtype = dict.get(obj, "/Subtype")
            if action == "/JavaScript" or "/JavaScript" in obj:
                features.add("javascript")
            if isinstance(action, str) and action in _EXTERNAL_ACTIONS:
                features.add("external_actions")
            if action == "/URI":
                features.add("hyperlinks")
            if ("/EmbeddedFiles" in obj or "/EF" in obj or "/AF" in obj
                    or subtype == "/FileAttachment"):
                features.add("attachments")
            if "/XFA" in obj:
                features.add("xfa")
            fields = dict.get(obj, "/Fields")
            if isinstance(fields, IndirectObject) or (
                    isinstance(fields, ArrayObject) and len(fields) > 0):
                features.add("forms")
            if ((isinstance(subtype, str) and subtype in _MEDIA_TYPES)
                    or "/RichMediaContent" in obj):
                features.add("multimedia")
            for key, value in obj.items():
                if scheduled >= max_objects:
                    complete = False
                    break
                if key not in _SKIP_KEYS:
                    add(value)
        except Exception:
            complete = False

    # Document-info declarations are hints, not conformance validation.
    try:
        info = reader.metadata
        if info is not None and any(key in info for key in
                                    ("/GTS_PDFXVersion", "/GTS_PDFXConformance")):
            features.add("pdfx_declared")
    except Exception:
        complete = False

    return {"features": sorted(features), "complete": complete,
            "objects_visited": visited, "object_budget": max_objects}


FEATURE_FINDINGS = {
    "javascript": ("pdf_javascript_present", "warning",
                   "PDF contains a JavaScript declaration. Review before printing."),
    "external_actions": ("pdf_external_actions_present", "warning",
                         "PDF declares external actions. Review before printing."),
    "hyperlinks": ("pdf_hyperlinks_present", "info",
                   "PDF contains URI links; destinations were not fetched."),
    "attachments": ("pdf_attachments_present", "warning",
                    "PDF declares attached/embedded files; none were extracted."),
    "forms": ("pdf_forms_present", "warning",
              "PDF contains interactive form fields; verify printed appearance."),
    "xfa": ("pdf_xfa_present", "warning",
            "PDF declares XFA form content; verify printed appearance."),
    "multimedia": ("pdf_multimedia_present", "warning",
                   "PDF declares interactive media; verify printed appearance."),
    "portfolio": ("pdf_portfolio_present", "warning",
                  "PDF declares a collection/portfolio; review before printing."),
    "pdfx_declared": ("pdfx_declaration_present", "info",
                      "PDF/X declaration found in document info; conformance is not validated."),
}
