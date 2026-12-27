#!/usr/bin/env python3
"""pptx_min.py — a dependency-free .pptx writer (zip + OOXML strings).

Used as the fallback when python-pptx is not installed in the runtime.  It writes
a complete package: theme, slide master, two layouts (title / title+content),
slides with title, bullets, pictures, footer and slide number, and speaker notes
(the notes master and notes slides are real parts, so the notes are editable in
PowerPoint / LibreOffice).

Only the features the skill needs are implemented on purpose; the produced file
is a normal, editable .pptx, not a picture of slides.
"""
from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

EMU_IN = 914400


def emu(inches: float) -> int:
    return int(round(inches * EMU_IN))


def _run(text: str, size_pt: float, bold=False, color="1F2937", font="Calibri",
         ea_font="Noto Sans CJK SC", italic=False) -> str:
    sz = int(round(size_pt * 100))
    b = ' b="1"' if bold else ""
    i = ' i="1"' if italic else ""
    return (
        f'<a:r><a:rPr lang="en-US" sz="{sz}"{b}{i} dirty="0">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
        f'<a:latin typeface="{escape(font)}"/><a:ea typeface="{escape(ea_font)}"/></a:rPr>'
        f'<a:t>{escape(text)}</a:t></a:r>')


def _para(text: str, size_pt: float, bold=False, color="1F2937", bullet=False,
          indent_level=0, font="Calibri", ea_font="Noto Sans CJK SC",
          align="l", space_before=600) -> str:
    ppr = [f'<a:pPr marL="{emu(0.26 + 0.26 * indent_level)}" indent="{-emu(0.24) if bullet else 0}" algn="{align}">']
    if bullet:
        ppr.append('<a:buFont typeface="Arial"/><a:buChar char="•"/>')
    else:
        ppr.append("<a:buNone/>")
    ppr.append(f'<a:spcBef><a:spcPts val="{int(space_before)}"/></a:spcBef>')
    ppr.append("</a:pPr>")
    return f"<a:p>{''.join(ppr)}{_run(text, size_pt, bold, color, font, ea_font)}</a:p>"


def _textbox(sid: int, name: str, x: float, y: float, w: float, h: float, paras: list[str],
             anchor="t") -> str:
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{escape(name)}"/>'
        f'<p:cNvSpPr txBox="1"><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/>'
        f'<a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        f'<p:txBody><a:bodyPr wrap="square" anchor="{anchor}" lIns="45720" tIns="45720" '
        f'rIns="45720" bIns="45720"><a:normAutofit/></a:bodyPr><a:lstStyle/>'
        f'{"".join(paras)}</p:txBody></p:sp>')


class Slide:
    def __init__(self, deck: "Deck", index: int):
        self.deck = deck
        self.index = index
        self.title = ""
        self.paras: list[str] = []
        self.notes = ""
        self.footer = ""
        self.pictures: list[tuple[str, float, float, float, float]] = []
        self.edits: list[str] = []

    # ---- content ----
    def set_title(self, text: str, size: float | None = None):
        self.title = text
        self.edits.append(f"title size {size or self.deck.title_pt}pt")
        self._title_pt = size or self.deck.title_pt

    def add_bullets(self, bullets: list[str], size: float | None = None, level: int = 0):
        pt = size or self.deck.body_pt
        for b in bullets:
            self.paras.append(_para(str(b), pt, bullet=True, indent_level=level,
                                    color=self.deck.body_color, space_before=self.deck.space_before))
        self.edits.append(f"{len(bullets)} bullet(s) at {pt}pt")

    def add_text(self, text: str, size: float | None = None, bold=False, color=None):
        self.paras.append(_para(str(text), size or self.deck.body_pt, bold=bold,
                                color=color or self.deck.body_color, space_before=300))
        self.edits.append("plain text line")

    def add_picture(self, path: str, x: float, y: float, w: float, h: float):
        self.pictures.append((str(path), x, y, w, h))
        self.edits.append(f"picture {Path(path).name}")

    def add_footer(self, text: str):
        self.footer = text
        self.edits.append("footer")

    def set_notes(self, text: str):
        self.notes = text
        self.edits.append(f"notes {len(text)} chars")


class Deck:
    def __init__(self, width_in=13.333, height_in=7.5, title_pt=28.0, body_pt=17.0,
                 body_color="1F2937", accent="1F4E79", font="Calibri",
                 ea_font="Noto Sans CJK SC", space_before=600):
        self.w, self.h = width_in, height_in
        self.title_pt, self.body_pt = title_pt, body_pt
        self.body_color, self.accent = body_color, accent
        self.font, self.ea_font = font, ea_font
        self.space_before = space_before
        self.slides: list[Slide] = []
        self.title_layout_used = False

    def add_slide(self) -> Slide:
        s = Slide(self, len(self.slides) + 1)
        self.slides.append(s)
        return s

    # ---- xml fragments ----
    def _slide_xml(self, s: Slide) -> str:
        shapes = []
        sid = 2
        # accent bar
        shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="Accent bar"/><p:cNvSpPr/>'
            f'<p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{emu(self.w)}" cy="{emu(0.08)}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            f'<a:solidFill><a:srgbClr val="{self.accent}"/></a:solidFill>'
            f'<a:ln><a:noFill/></a:ln></p:spPr>'
            f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>')
        sid += 1
        title_pt = getattr(s, "_title_pt", self.title_pt)
        shapes.append(_textbox(sid, "Title", 0.55, 0.28, self.w - 1.1, 0.9,
                               [_para(s.title, title_pt, bold=True, color=self.accent,
                                      font=self.font, ea_font=self.ea_font, space_before=0)]))
        sid += 1
        if s.paras:
            shapes.append(_textbox(sid, "Body", 0.6, 1.3, self.w - 1.2, self.h - 2.3,
                                   s.paras))
            sid += 1
        for (path, x, y, w, h) in s.pictures:
            rid = f"rId{10 + self._img_rid[(s.index, path)]}"
            shapes.append(
                f'<p:pic><p:nvPicPr><p:cNvPr id="{sid}" name="{escape(Path(path).name)}"/>'
                f'<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch>'
                f'</p:blipFill><p:spPr><a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/>'
                f'<a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
            sid += 1
        foot = s.footer or ""
        if foot:
            shapes.append(_textbox(sid, "Footer", 0.55, self.h - 0.55, self.w - 1.9, 0.35,
                                   [_para(foot, 10, color="6B7280", space_before=0,
                                          font=self.font, ea_font=self.ea_font)]))
            sid += 1
        shapes.append(_textbox(sid, "Slide number", self.w - 1.1, self.h - 0.55, 0.6, 0.35,
                               [_para(str(s.index), 10, color="6B7280", align="r",
                                      space_before=0, font=self.font, ea_font=self.ea_font)]))
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sld xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
            f'<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
            f'<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            f'{"".join(shapes)}</p:spTree></p:cSld>'
            f'<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')

    def _notes_xml(self, s: Slide) -> str:
        paras = "".join(_para(line, 12, color="000000", space_before=200, font=self.font,
                              ea_font=self.ea_font)
                        for line in (s.notes.split("\n") or [""]))
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:notes xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
            f'<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            f'</p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr>'
            f'<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr>'
            f'</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>{paras}</p:txBody></p:sp>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="Slide Number"/><p:cNvSpPr/>'
            f'<p:nvPr><p:ph type="sldNum" sz="quarter" idx="10"/></p:nvPr></p:nvSpPr>'
            f'<p:spPr/>'
            f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:fld id="{{B1F1A1B0-0000-0000-0000-000000000001}}" '
            f'type="slidenum"><a:t>{s.index}</a:t></a:fld></a:p></p:txBody></p:sp>'
            f'</p:spTree></p:cSld></p:notes>')

    def _theme_xml(self) -> str:
        a = self.accent
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<a:theme xmlns:a="{NS_A}" name="SkillTheme">'
            f'<a:themeElements><a:clrScheme name="Skill">'
            f'<a:dk1><a:srgbClr val="1F2937"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
            f'<a:dk2><a:srgbClr val="{a}"/></a:dk2><a:lt2><a:srgbClr val="F3F6FA"/></a:lt2>'
            f'<a:accent1><a:srgbClr val="{a}"/></a:accent1><a:accent2><a:srgbClr val="2E7D6B"/></a:accent2>'
            f'<a:accent3><a:srgbClr val="B45309"/></a:accent3><a:accent4><a:srgbClr val="6D28D9"/></a:accent4>'
            f'<a:accent5><a:srgbClr val="0369A1"/></a:accent5><a:accent6><a:srgbClr val="9F1239"/></a:accent6>'
            f'<a:hlink><a:srgbClr val="0369A1"/></a:hlink><a:folHlink><a:srgbClr val="6D28D9"/></a:folHlink>'
            f'</a:clrScheme><a:fontScheme name="Skill">'
            f'<a:majorFont><a:latin typeface="{escape(self.font)}"/><a:ea typeface="{escape(self.ea_font)}"/>'
            f'<a:cs typeface=""/></a:majorFont>'
            f'<a:minorFont><a:latin typeface="{escape(self.font)}"/><a:ea typeface="{escape(self.ea_font)}"/>'
            f'<a:cs typeface=""/></a:minorFont></a:fontScheme>'
            f'<a:fmtScheme name="Skill"><a:fillStyleLst>'
            f'<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            f'<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            f'<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
            f'<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
            f'<a:ln w="25400"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
            f'<a:ln w="38100"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
            f'<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle>'
            f'<a:effectStyle><a:effectLst/></a:effectStyle>'
            f'<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
            f'<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            f'<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            f'<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
            f'</a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')

    def _master_xml(self) -> str:
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sldMaster xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
            f'<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>'
            f'<a:effectLst/></p:bgPr></p:bg><p:spTree>'
            f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
            f'<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title Placeholder"/><p:cNvSpPr>'
            f'<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{emu(0.55)}" y="{emu(0.3)}"/>'
            f'<a:ext cx="{emu(self.w - 1.1)}" cy="{emu(0.9)}"/></a:xfrm></p:spPr>'
            f'<p:txBody><a:bodyPr anchor="t"/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p>'
            f'</p:txBody></p:sp>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="Body Placeholder"/><p:cNvSpPr>'
            f'<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{emu(0.6)}" y="{emu(1.35)}"/>'
            f'<a:ext cx="{emu(self.w - 1.2)}" cy="{emu(self.h - 2.35)}"/></a:xfrm></p:spPr>'
            f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
            f'</p:spTree></p:cSld>'
            f'<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
            f'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
            f'folHlink="folHlink"/>'
            f'<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
            f'<p:sldLayoutId id="2147483650" r:id="rId2"/></p:sldLayoutIdLst>'
            f'<p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="2800"/></a:lvl1pPr></p:titleStyle>'
            f'<p:bodyStyle><a:lvl1pPr><a:defRPr sz="1700"/></a:lvl1pPr></p:bodyStyle>'
            f'<p:otherStyle><a:defRPr sz="1400"/></p:otherStyle></p:txStyles></p:sldMaster>')

    def _layout_xml(self, kind: str) -> str:
        ph = (f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr><a:spLocks noGrp="1"/>'
              f'</p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr/>'
              f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p>'
              f'</p:txBody></p:sp>')
        if kind == "content":
            ph += (f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content Placeholder"/><p:cNvSpPr>'
                   f'<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph idx="1"/></p:nvPr></p:nvSpPr>'
                   f'<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>'
                   f'<a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>')
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sldLayout xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}" type="'
            f'{"obj" if kind == "content" else "title"}" preserve="1">'
            f'<p:cSld name="{"Title and Content" if kind == "content" else "Title"}">'
            f'<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            f'</p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{ph}'
            f'</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')

    def _notes_master_xml(self) -> str:
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:notesMaster xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
            f'<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            f'</p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr>'
            f'<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr>'
            f'</p:nvSpPr><p:spPr><a:xfrm><a:off x="{emu(0.5)}" y="{emu(0.8)}"/>'
            f'<a:ext cx="{emu(6.0)}" cy="{emu(8.0)}"/></a:xfrm></p:spPr>'
            f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p>'
            f'</p:txBody></p:sp></p:spTree></p:cSld>'
            f'<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
            f'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
            f'folHlink="folHlink"/></p:notesMaster>')

    # ---- package ----
    def save(self, path: str | Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        media, self._img_rid = {}, {}
        for s in self.slides:
            for (p, *_rest) in s.pictures:
                if p not in media:
                    media[p] = f"image{len(media) + 1}{Path(p).suffix.lower() or '.png'}"
        for i, s in enumerate(self.slides, start=1):
            for (p, *_rest) in s.pictures:
                self._img_rid[(s.index, p)] = 1 + list(media).index(p)

        ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
              '<Default Extension="xml" ContentType="application/xml"/>',
              '<Default Extension="png" ContentType="image/png"/>',
              '<Default Extension="jpeg" ContentType="image/jpeg"/>',
              '<Default Extension="jpg" ContentType="image/jpeg"/>',
              '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
              '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
              '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
              '<Override PartName="/ppt/slideLayouts/slideLayout2.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
              '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>',
              '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
              '<Override PartName="/ppt/presProps.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presProps+xml"/>',
              '<Override PartName="/ppt/viewProps.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.viewProps+xml"/>',
              '<Override PartName="/ppt/tableStyles.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.tableStyles+xml"/>',
              '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
              '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>']
        for i in range(1, len(self.slides) + 1):
            ct.append(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')
            ct.append(f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>')
        ct.append("</Types>")

        pres = [
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            f'<p:presentation xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}" saveSubsetFonts="1">',
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>',
            '<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>',
            "<p:sldIdLst>"]
        pres_rels = [
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
            f'<Relationship Id="rId1" Type="{REL}/slideMaster" Target="slideMasters/slideMaster1.xml"/>',
            f'<Relationship Id="rId2" Type="{REL}/notesMaster" Target="notesMasters/notesMaster1.xml"/>',
            f'<Relationship Id="rId3" Type="{REL}/theme" Target="theme/theme1.xml"/>',
            f'<Relationship Id="rId4" Type="{REL}/presProps" Target="presProps.xml"/>',
            f'<Relationship Id="rId5" Type="{REL}/viewProps" Target="viewProps.xml"/>',
            f'<Relationship Id="rId6" Type="{REL}/tableStyles" Target="tableStyles.xml"/>']
        for i in range(1, len(self.slides) + 1):
            sid = 255 + i
            rid = f"rId{10 + i}"
            pres.append(f'<p:sldId id="{sid}" r:id="{rid}"/>')
            pres_rels.append(f'<Relationship Id="{rid}" Type="{REL}/slide" Target="slides/slide{i}.xml"/>')
        pres.append("</p:sldIdLst>")
        pres.append(f'<p:sldSz cx="{emu(self.w)}" cy="{emu(self.h)}" type="screen16x9"/>')
        pres.append('<p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
        pres_rels.append("</Relationships>")

        parts = {
            "[Content_Types].xml": "".join(ct),
            "_rels/.rels":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="ppt/presentation.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                f'<Relationship Id="rId3" Type="{REL}/extended-properties" Target="docProps/app.xml"/>'
                "</Relationships>",
            "docProps/core.xml":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
                'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                "<dc:title>Skill deck</dc:title><dc:creator>figure-to-slides skill</dc:creator>"
                '<dcterms:created xsi:type="dcterms:W3CDTF">2024-01-01T00:00:00Z</dcterms:created>'
                "</cp:coreProperties>",
            "docProps/app.xml":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
                'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
                "<Application>skill</Application>"
                f"<Slides>{len(self.slides)}</Slides>"
                "<Notes>1</Notes><HiddenSlides>0</HiddenSlides></Properties>",
            "ppt/presentation.xml": "".join(pres),
            "ppt/_rels/presentation.xml.rels": "".join(pres_rels),
            "ppt/presProps.xml":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<p:presentationPr xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}"/>',
            "ppt/viewProps.xml":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<p:viewPr xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">'
                '<p:normalViewPr><p:restoredLeft sz="15620"/><p:restoredTop sz="94660"/>'
                "</p:normalViewPr><p:gridSpacing cx=\"76200\" cy=\"76200\"/></p:viewPr>",
            "ppt/tableStyles.xml":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<a:tblStyleLst xmlns:a="{NS_A}" def="{{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}}"/>',
            "ppt/theme/theme1.xml": self._theme_xml(),
            "ppt/slideMasters/slideMaster1.xml": self._master_xml(),
            "ppt/slideMasters/_rels/slideMaster1.xml.rels":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{REL}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                f'<Relationship Id="rId2" Type="{REL}/slideLayout" Target="../slideLayouts/slideLayout2.xml"/>'
                f'<Relationship Id="rId3" Type="{REL}/theme" Target="../theme/theme1.xml"/>'
                "</Relationships>",
            "ppt/slideLayouts/slideLayout1.xml": self._layout_xml("title"),
            "ppt/slideLayouts/slideLayout2.xml": self._layout_xml("content"),
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{REL}/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
                "</Relationships>",
            "ppt/slideLayouts/_rels/slideLayout2.xml.rels":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{REL}/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
                "</Relationships>",
            "ppt/notesMasters/notesMaster1.xml": self._notes_master_xml(),
            "ppt/notesMasters/_rels/notesMaster1.xml.rels":
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{REL}/theme" Target="../theme/theme1.xml"/>'
                "</Relationships>",
        }
        for i, s in enumerate(self.slides, start=1):
            parts[f"ppt/slides/slide{i}.xml"] = self._slide_xml(s)
            rels = [
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
                f'<Relationship Id="rId1" Type="{REL}/slideLayout" Target="../slideLayouts/slideLayout2.xml"/>',
                f'<Relationship Id="rId9" Type="{REL}/notesSlide" Target="../notesSlides/notesSlide{i}.xml"/>']
            seen = set()
            for (p, *_r) in s.pictures:
                n = self._img_rid[(s.index, p)]
                if n in seen:
                    continue
                seen.add(n)
                rels.append(f'<Relationship Id="rId{10 + n}" Type="{REL}/image" Target="../media/{media[p]}"/>')
            rels.append("</Relationships>")
            parts[f"ppt/slides/_rels/slide{i}.xml.rels"] = "".join(rels)
            parts[f"ppt/notesSlides/notesSlide{i}.xml"] = self._notes_xml(s)
            parts[f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels"] = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{REL}/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
                f'<Relationship Id="rId2" Type="{REL}/slide" Target="../slides/slide{i}.xml"/>'
                "</Relationships>")

        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name, blob in parts.items():
                z.writestr(name, blob)
            for p, name in media.items():
                z.write(p, f"ppt/media/{name}")
        return {"slides": len(self.slides), "media": len(media), "bytes": path.stat().st_size}
